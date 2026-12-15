from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
import datetime


class Book(models.Model):
    title = models.CharField(max_length=300)
    authors = models.CharField(max_length=300, blank=True, default="Unknown")
    genre = models.CharField(max_length=150, blank=True, default="General")
    description = models.TextField(blank=True)
    cover_url = models.URLField(blank=True, null=True)
    goodreads_rating = models.FloatField(default=0)
    avg_rating = models.FloatField(default=0)
    rental_price = models.DecimalField(max_digits=6, decimal_places=2, default=50.00)
    stock = models.PositiveIntegerField(default=5)

    def __str__(self):
        return self.title

    def update_avg_rating(self):
        ratings = self.ratings.all()
        if ratings.exists():
            self.avg_rating = round(sum(r.rating for r in ratings) / ratings.count(), 2)
            self.save(update_fields=['avg_rating'])


class RentalTransaction(models.Model):
    STATUS_ACTIVE = 'active'
    STATUS_RETURNED = 'returned'
    STATUS_OVERDUE = 'overdue'
    STATUS_CHOICES = [
        (STATUS_ACTIVE, 'Active'),
        (STATUS_RETURNED, 'Returned'),
        (STATUS_OVERDUE, 'Overdue'),
    ]

    customer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='rentals')
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name='rentals')
    rental_date = models.DateTimeField(default=timezone.now)
    due_date = models.DateField()
    return_date = models.DateField(null=True, blank=True)
    price_charged = models.DecimalField(max_digits=6, decimal_places=2)
    discount_applied = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_ACTIVE)

    def __str__(self):
        return f"{self.customer.username} → {self.book.title} ({self.status})"

    def is_overdue(self):
        if self.status == self.STATUS_ACTIVE:
            return datetime.date.today() > self.due_date
        return False

    def save(self, *args, **kwargs):
        if not self.due_date:
            self.due_date = (timezone.now() + datetime.timedelta(days=14)).date()
        super().save(*args, **kwargs)


class BookRating(models.Model):
    customer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='book_ratings')
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name='ratings')
    rating = models.PositiveSmallIntegerField()   # 1-5
    review_text = models.TextField(blank=True)
    date_given = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ('customer', 'book')

    def __str__(self):
        return f"{self.customer.username} rated {self.book.title}: {self.rating}/5"


class Wishlist(models.Model):
    customer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='wishlist_items')
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name='wishlisted_by')
    added_on = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ('customer', 'book')

    def __str__(self):
        return f"{self.customer.username} → {self.book.title}"