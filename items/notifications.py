from django.conf import settings
from django.core.mail import send_mail


def _recipient_email(user):
    return user.email or f'{user.username}@sharehub.local'


def notify_new_request(borrow_req):
    owner = borrow_req.item.owner
    send_mail(
        subject=f'[ShareHub] New borrow request for {borrow_req.item.title}',
        message=(
            f'Hi {owner.username},\n\n'
            f'{borrow_req.borrower.username} requested to borrow "{borrow_req.item.title}" '
            f'from {borrow_req.requested_from} to {borrow_req.due_date}.\n'
            f'Message: {borrow_req.message or "(none)"}\n'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[_recipient_email(owner)],
        fail_silently=True,
    )


def notify_request_approved(borrow_req):
    borrower = borrow_req.borrower
    owner = borrow_req.item.owner
    send_mail(
        subject=f'[ShareHub] Request approved for {borrow_req.item.title}',
        message=(
            f'Hi {borrower.username},\n\n'
            f'{owner.username} approved your request for "{borrow_req.item.title}" '
            f'({borrow_req.requested_from} to {borrow_req.due_date}).\n'
            f'Owner contact: {owner.profile.phone or "Not provided"} ({owner.profile.area or borrow_req.item.area}).\n'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[_recipient_email(borrower)],
        fail_silently=True,
    )


def notify_request_declined(borrow_req):
    borrower = borrow_req.borrower
    send_mail(
        subject=f'[ShareHub] Request declined for {borrow_req.item.title}',
        message=(
            f'Hi {borrower.username},\n\n'
            f'Your request for "{borrow_req.item.title}" was declined by {borrow_req.item.owner.username}.\n'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[_recipient_email(borrower)],
        fail_silently=True,
    )


def notify_request_returned(borrow_req):
    borrower = borrow_req.borrower
    send_mail(
        subject=f'[ShareHub] Return confirmed for {borrow_req.item.title}',
        message=(
            f'Hi {borrower.username},\n\n'
            f'{borrow_req.item.owner.username} marked "{borrow_req.item.title}" as returned.\n'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[_recipient_email(borrower)],
        fail_silently=True,
    )


def notify_request_overdue(borrow_req):
    borrower = borrow_req.borrower
    send_mail(
        subject=f'[ShareHub] Overdue reminder: {borrow_req.item.title}',
        message=(
            f'Hi {borrower.username},\n\n'
            f'"{borrow_req.item.title}" was due on {borrow_req.due_date} '
            f'({borrow_req.days_overdue} day(s) overdue). Please return it to {borrow_req.item.owner.username}.\n'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[_recipient_email(borrower)],
        fail_silently=True,
    )


def notify_issue_resolved(issue):
    reporter = issue.reporter
    send_mail(
        subject=f'[ShareHub] Issue resolved: {issue.category}',
        message=(
            f'Hi {reporter.username},\n\n'
            f'Your reported issue ({issue.category}) has been marked Resolved by '
            f'{issue.resolved_by.username if issue.resolved_by else "a Community Manager"}.\n'
            f'Manager note: {issue.manager_note or "(none)"}\n'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[_recipient_email(reporter)],
        fail_silently=True,
    )


def notify_wanted_offer(offer):
    requester = offer.wanted.requester
    item_line = f'Offered item: {offer.item.title}\n' if offer.item else ''
    send_mail(
        subject=f'[ShareHub] New offer for "{offer.wanted.title}"',
        message=(
            f'Hi {requester.username},\n\n'
            f'{offer.offered_by.username} offered to help with your request "{offer.wanted.title}".\n'
            f'{item_line}'
            f'Message: {offer.message or "(none)"}\n'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[_recipient_email(requester)],
        fail_silently=True,
    )


def notify_extension_requested(ext):
    req = ext.borrow_request
    owner = req.item.owner
    send_mail(
        subject=f'[ShareHub] Extension requested for {req.item.title}',
        message=(
            f'Hi {owner.username},\n\n'
            f'{req.borrower.username} requested an extension for "{req.item.title}".\n'
            f'Current due date: {req.due_date}\n'
            f'Requested new due date: {ext.requested_due_date}\n'
            f'Reason: {ext.reason or "(none)"}\n'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[_recipient_email(owner)],
        fail_silently=True,
    )


def notify_extension_approved(ext, old_due_date):
    req = ext.borrow_request
    borrower = req.borrower
    send_mail(
        subject=f'[ShareHub] Extension approved for {req.item.title}',
        message=(
            f'Hi {borrower.username},\n\n'
            f'{req.item.owner.username} approved your extension for "{req.item.title}".\n'
            f'Previous due date: {old_due_date}\n'
            f'New due date: {ext.requested_due_date}\n'
            f'Reason: {ext.reason or "(none)"}\n'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[_recipient_email(borrower)],
        fail_silently=True,
    )


def notify_extension_declined(ext):
    req = ext.borrow_request
    borrower = req.borrower
    send_mail(
        subject=f'[ShareHub] Extension declined for {req.item.title}',
        message=(
            f'Hi {borrower.username},\n\n'
            f'{req.item.owner.username} declined your extension request for "{req.item.title}".\n'
            f'Current due date: {req.due_date}\n'
            f'Requested new due date: {ext.requested_due_date}\n'
            f'Reason: {ext.reason or "(none)"}\n'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[_recipient_email(borrower)],
        fail_silently=True,
    )
