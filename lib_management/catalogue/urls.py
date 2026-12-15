from django.urls import path
from . import views

urlpatterns = [
    path('', views.book_list, name='book_list'),
    path('<int:pk>/', views.book_detail, name='book_detail'),
    path('<int:pk>/rent/', views.rent_book, name='rent_book'),
    path('return/<int:rental_id>/', views.return_book, name='return_book'),
    path('<int:book_pk>/rate/', views.rate_book, name='rate_book'),
    path('<int:pk>/wishlist/', views.toggle_wishlist, name='toggle_wishlist'),
    path('my-library/', views.my_library, name='my_library'),
    path('admin-dashboard/', views.admin_dashboard, name='admin_dashboard'),
    path('admin-dashboard/return/<int:rental_id>/', views.admin_return_book, name='admin_return_book'),
    path('admin-dashboard/book/add/', views.admin_add_book, name='admin_add_book'),
    path('admin-dashboard/book/<int:pk>/update/', views.admin_update_book, name='admin_update_book'),
    path('api/search/', views.api_search, name='api_search'),
]
