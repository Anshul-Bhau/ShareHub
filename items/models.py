from django.contrib.auth.models import User
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver


class Profile(models.Model):
    """Stores community area and contact phone for a user."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    area = models.CharField('Neighbourhood / Area', max_length=120, blank=True)
    phone = models.CharField('Phone Number', max_length=30, blank=True)

    def __str__(self):
        return f'{self.user.username} ({self.area or "No area"})'


@receiver(post_save, sender=User)
def create_or_update_user_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.create(user=instance)
    elif hasattr(instance, 'profile'):
        instance.profile.save()
