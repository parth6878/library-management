from django.contrib import admin
from .models import Book, RentalTransaction, BookRating, Wishlist


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ('title', 'authors', 'genre', 'rental_price', 'stock', 'avg_rating')
    search_fields = ('title', 'authors', 'genre')
    list_filter = ('genre',)


@admin.register(RentalTransaction)
class RentalTransactionAdmin(admin.ModelAdmin):
    list_display = ('customer', 'book', 'rental_date', 'due_date', 'return_date', 'price_charged', 'discount_applied', 'status')
    list_filter = ('status', 'due_date')
    search_fields = ('customer__username', 'book__title')


@admin.register(BookRating)
class BookRatingAdmin(admin.ModelAdmin):
    list_display = ('customer', 'book', 'rating', 'date_given')
    list_filter = ('rating',)
    search_fields = ('customer__username', 'book__title')


@admin.register(Wishlist)
class WishlistAdmin(admin.ModelAdmin):
    list_display = ('customer', 'book', 'added_on')
    search_fields = ('customer__username', 'book__title')
