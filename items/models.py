from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, F
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone


class Profile(models.Model):
    """Stores community area, contact phone, and role for a user."""

    class Role(models.TextChoices):
        MEMBER = 'member', 'Member'
        MANAGER = 'manager', 'Community Manager'

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    area = models.CharField('Neighbourhood / Area', max_length=120, blank=True)
    phone = models.CharField('Phone Number', max_length=30, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    managed_area = models.CharField('Managed Area', max_length=120, blank=True)

    def __str__(self):
        return f'{self.user.username} ({self.area or "No area"})'

    @property
    def is_manager(self):
        return self.role == self.Role.MANAGER

    @property
    def returned_on_time_count(self):
        return self.user.borrow_requests.filter(
            status=BorrowRequest.Status.RETURNED,
            returned_at__isnull=False,
            returned_at__lte=F('due_date'),
        ).count()

    @property
    def total_returned_count(self):
        return self.user.borrow_requests.filter(
            status=BorrowRequest.Status.RETURNED,
        ).count()

    @property
    def average_rating(self):
        agg = self.user.borrow_requests.filter(
            borrower_rating__isnull=False,
        ).aggregate(avg=Avg('borrower_rating'))
        return round(agg['avg'], 1) if agg['avg'] is not None else None

    @property
    def rating_count(self):
        return self.user.borrow_requests.filter(borrower_rating__isnull=False).count()

    @property
    def trust_level(self):
        completed = self.total_returned_count
        if completed < 2:
            return 'New'

        on_time_rate = self.returned_on_time_count / completed
        avg = self.average_rating
        has_overdue = self.user.borrow_requests.filter(
            status=BorrowRequest.Status.APPROVED,
            due_date__lt=timezone.localdate(),
        ).exists()

        if (
            completed >= 5
            and on_time_rate >= 0.9
            and (avg is None or avg >= 4.0)
            and not has_overdue
        ):
            return 'Trusted'

        if completed >= 2 and on_time_rate >= 0.75 and (avg is None or avg >= 3.0):
            return 'Reliable'

        return 'New'

    @property
    def trust_rank(self):
        return {'New': 0, 'Reliable': 1, 'Trusted': 2}[self.trust_level]


@receiver(post_save, sender=User)
def create_or_update_user_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.create(user=instance)
    elif hasattr(instance, 'profile'):
        instance.profile.save()


class Item(models.Model):
    """An item listed by a community member for borrowing."""

    class Category(models.TextChoices):
        BOOK = 'Book', 'Book'
        TOOL = 'Tool', 'Tool'
        EQUIPMENT = 'Equipment', 'Equipment'
        OTHER = 'Other', 'Other'

    class Condition(models.TextChoices):
        LIKE_NEW = 'Like New', 'Like New'
        GOOD = 'Good', 'Good'
        FAIR = 'Fair', 'Fair'
        WORN = 'Worn', 'Worn'

    class MinTrustLevel(models.TextChoices):
        ANYONE = 'Anyone', 'Anyone'
        RELIABLE = 'Reliable', 'Reliable'
        TRUSTED = 'Trusted', 'Trusted'

    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='owned_items')
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    condition = models.CharField(max_length=20, choices=Condition.choices, default=Condition.GOOD)
    photo = models.ImageField(upload_to='items/', blank=True, null=True)
    area = models.CharField('Neighbourhood / Area', max_length=120)
    min_trust_level = models.CharField(
        'Minimum Borrower Trust',
        max_length=20,
        choices=MinTrustLevel.choices,
        default=MinTrustLevel.ANYONE,
    )
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.title} ({self.owner.username})'

    @property
    def required_trust_rank(self):
        return {'Anyone': 0, 'Reliable': 1, 'Trusted': 2}.get(self.min_trust_level, 0)

    def has_overlapping_approved_request(self, start_date, end_date, exclude_pk=None):
        """Return True if an approved request overlaps [start_date, end_date]."""
        qs = self.borrow_requests.filter(
            status=BorrowRequest.Status.APPROVED,
            requested_from__lte=end_date,
            due_date__gte=start_date,
        )
        if exclude_pk is not None:
            qs = qs.exclude(pk=exclude_pk)
        return qs.exists()


class BorrowRequest(models.Model):
    """A request from a borrower to borrow an owner's item for a date range."""

    class Status(models.TextChoices):
        PENDING = 'Pending', 'Pending'
        APPROVED = 'Approved', 'Approved'
        DECLINED = 'Declined', 'Declined'
        RETURNED = 'Returned', 'Returned'

    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name='borrow_requests')
    borrower = models.ForeignKey(User, on_delete=models.CASCADE, related_name='borrow_requests')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    requested_from = models.DateField()
    due_date = models.DateField()
    message = models.TextField(blank=True)
    returned_at = models.DateField(null=True, blank=True)
    borrower_rating = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    rating_comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.item.title} -> {self.borrower.username} ({self.status})'

    @property
    def is_overdue(self):
        return (
            self.status == self.Status.APPROVED
            and self.due_date < timezone.localdate()
        )

    @property
    def days_overdue(self):
        if not self.is_overdue:
            return 0
        return (timezone.localdate() - self.due_date).days

    @property
    def returned_on_time(self):
        return (
            self.status == self.Status.RETURNED
            and self.returned_at is not None
            and self.returned_at <= self.due_date
        )

    @property
    def pending_extension(self):
        return self.extensions.filter(status=LoanExtension.Status.PENDING).first()


class Issue(models.Model):
    """An issue reported by a member for a Community Manager to review."""

    class Category(models.TextChoices):
        DAMAGED_ITEM = 'Damaged item', 'Damaged item'
        NOT_RETURNED = 'Not returned', 'Not returned'
        DISPUTE = 'Dispute', 'Dispute'
        SAFETY = 'Safety', 'Safety'
        OTHER = 'Other', 'Other'

    class Status(models.TextChoices):
        OPEN = 'Open', 'Open'
        IN_PROGRESS = 'In Progress', 'In Progress'
        RESOLVED = 'Resolved', 'Resolved'

    reporter = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reported_issues')
    item = models.ForeignKey(
        Item, on_delete=models.SET_NULL, null=True, blank=True, related_name='issues'
    )
    borrow_request = models.ForeignKey(
        BorrowRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name='issues'
    )
    area = models.CharField(max_length=120, blank=True)
    category = models.CharField(
        max_length=30, choices=Category.choices, default=Category.OTHER
    )
    description = models.TextField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    manager_note = models.TextField(blank=True)
    resolved_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='resolved_issues',
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.category} by {self.reporter.username} ({self.status})'

    def save(self, *args, **kwargs):
        if not self.area:
            if self.item and self.item.area:
                self.area = self.item.area
            elif self.borrow_request and self.borrow_request.item and self.borrow_request.item.area:
                self.area = self.borrow_request.item.area
            elif hasattr(self.reporter, 'profile') and self.reporter.profile.area:
                self.area = self.reporter.profile.area
        super().save(*args, **kwargs)


class ItemWanted(models.Model):
    """A community request board post where a member asks for an item they need."""

    class Status(models.TextChoices):
        OPEN = 'Open', 'Open'
        FULFILLED = 'Fulfilled', 'Fulfilled'
        CLOSED = 'Closed', 'Closed'

    requester = models.ForeignKey(User, on_delete=models.CASCADE, related_name='wanted_posts')
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    category = models.CharField(
        max_length=20, choices=Item.Category.choices, default=Item.Category.OTHER
    )
    area = models.CharField('Neighbourhood / Area', max_length=120)
    needed_from = models.DateField()
    needed_until = models.DateField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.title} ({self.requester.username} - {self.status})'


class WantedOffer(models.Model):
    """An offer from a neighbour on an ItemWanted post (one offer per user per post)."""

    wanted = models.ForeignKey(ItemWanted, on_delete=models.CASCADE, related_name='offers')
    offered_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='wanted_offers')
    item = models.ForeignKey(
        Item, on_delete=models.SET_NULL, null=True, blank=True, related_name='wanted_offers'
    )
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['wanted', 'offered_by'],
                name='unique_offer_per_user_per_post',
            )
        ]

    def __str__(self):
        return f'Offer by {self.offered_by.username} on {self.wanted.title}'


class LoanExtension(models.Model):
    """A borrower's request to extend the due_date of an approved BorrowRequest."""

    class Status(models.TextChoices):
        PENDING = 'Pending', 'Pending'
        APPROVED = 'Approved', 'Approved'
        DECLINED = 'Declined', 'Declined'
        CANCELLED = 'Cancelled', 'Cancelled'

    borrow_request = models.ForeignKey(
        BorrowRequest, on_delete=models.CASCADE, related_name='extensions'
    )
    requested_due_date = models.DateField()
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Extension to {self.requested_due_date} for {self.borrow_request} ({self.status})'
