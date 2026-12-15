from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, Sum, Avg
from django.http import JsonResponse
from django.utils import timezone
import datetime
import decimal

from .models import Book, RentalTransaction, BookRating, Wishlist
from accounts.models import CustomerProfile, get_discount_pct


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_genres():
    return (
        Book.objects.values_list('genre', flat=True)
        .exclude(genre='')
        .distinct()[:12]
    )


def _build_book_filter(request):
    query = request.GET.get('q', '').strip()
    search_by = request.GET.get('search_by', 'all').strip()
    selected_genre = request.GET.get('genre', '').strip()
    sort_by = request.GET.get('sort', 'rating')

    books = Book.objects.all()

    if query:
        terms = query.split()
        q_filter = Q()
        if search_by == 'title':
            for term in terms:
                q_filter &= Q(title__icontains=term)
        elif search_by == 'author':
            for term in terms:
                q_filter &= Q(authors__icontains=term)
        elif search_by == 'genre':
            for term in terms:
                q_filter &= Q(genre__icontains=term)
        else:
            for term in terms:
                q_filter &= (Q(title__icontains=term) | Q(authors__icontains=term) | Q(genre__icontains=term))
        books = books.filter(q_filter)

    if selected_genre:
        books = books.filter(genre__iexact=selected_genre)

    if sort_by == 'price_asc':
        books = books.order_by('rental_price')
    elif sort_by == 'price_desc':
        books = books.order_by('-rental_price')
    elif sort_by == 'title':
        books = books.order_by('title')
    else:
        books = books.order_by('-goodreads_rating', 'title')

    return books, query, search_by, selected_genre, sort_by


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------

def book_list(request):
    books, query, search_by, selected_genre, sort_by = _build_book_filter(request)
    genres = _get_genres()

    paginator = Paginator(books, 16)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # Wishlist IDs for logged-in user
    wishlist_ids = set()
    if request.user.is_authenticated:
        wishlist_ids = set(
            Wishlist.objects.filter(customer=request.user)
            .values_list('book_id', flat=True)
        )

    return render(request, 'catalogue/book_list.html', {
        'page_obj': page_obj,
        'books': page_obj.object_list,
        'total_count': paginator.count,
        'query': query,
        'search_by': search_by,
        'selected_genre': selected_genre,
        'sort_by': sort_by,
        'genres': genres,
        'wishlist_ids': wishlist_ids,
    })


def book_detail(request, pk):
    book = get_object_or_404(Book, pk=pk)
    related_books = (
        Book.objects.filter(genre=book.genre)
        .exclude(pk=book.pk)
        .order_by('-goodreads_rating')[:4]
    )

    # TF-IDF recommendations
    recommended = _get_recommendations(book, limit=4)

    user_rating = None
    has_active_rental = False
    has_returned_rental = False
    in_wishlist = False
    discount_pct = 0
    tier_label = None
    discounted_price = book.rental_price
    discount_amount = decimal.Decimal('0.00')

    if request.user.is_authenticated:
        profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
        discount_pct = get_discount_pct(profile.reliability_score)
        tier_label = profile.tier_label()
        if discount_pct > 0:
            discount_amount = (book.rental_price * decimal.Decimal(discount_pct) / 100).quantize(decimal.Decimal('0.01'))
            discounted_price = book.rental_price - discount_amount

        user_rating = BookRating.objects.filter(customer=request.user, book=book).first()
        has_active_rental = RentalTransaction.objects.filter(
            customer=request.user,
            book=book,
            status__in=[RentalTransaction.STATUS_ACTIVE, RentalTransaction.STATUS_OVERDUE]
        ).exists()
        has_returned_rental = RentalTransaction.objects.filter(
            customer=request.user, book=book, status=RentalTransaction.STATUS_RETURNED
        ).exists()
        in_wishlist = Wishlist.objects.filter(customer=request.user, book=book).exists()

    reviews = BookRating.objects.filter(book=book).select_related('customer').order_by('-date_given')[:10]

    return render(request, 'catalogue/book_detail.html', {
        'book': book,
        'related_books': related_books,
        'recommended': recommended,
        'user_rating': user_rating,
        'has_active_rental': has_active_rental,
        'has_returned_rental': has_returned_rental,
        'in_wishlist': in_wishlist,
        'reviews': reviews,
        'discount_pct': discount_pct,
        'tier_label': tier_label,
        'discounted_price': discounted_price,
        'discount_amount': discount_amount,
    })


# ---------------------------------------------------------------------------
# Recommendation Engine (TF-IDF + cosine similarity)
# ---------------------------------------------------------------------------

def _get_recommendations(book, limit=4):
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity

        all_books = list(Book.objects.exclude(pk=book.pk)[:200])
        if not all_books:
            return []

        def corpus_text(b):
            return f"{b.genre} {b.authors} {b.description[:300]}"

        texts = [corpus_text(book)] + [corpus_text(b) for b in all_books]
        tfidf = TfidfVectorizer(stop_words='english', max_features=500)
        matrix = tfidf.fit_transform(texts)
        scores = cosine_similarity(matrix[0:1], matrix[1:])[0]

        scored = sorted(zip(scores, all_books), reverse=True)
        return [b for _, b in scored[:limit]]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Rental (Rent / Return)
# ---------------------------------------------------------------------------

@login_required
def rent_book(request, pk):
    book = get_object_or_404(Book, pk=pk)

    if request.method != 'POST':
        return redirect('book_detail', pk=pk)

    if book.stock <= 0:
        messages.error(request, f'Sorry, "{book.title}" is currently out of stock.')
        return redirect('book_detail', pk=pk)

    already_renting = RentalTransaction.objects.filter(
        customer=request.user,
        book=book,
        status__in=[RentalTransaction.STATUS_ACTIVE, RentalTransaction.STATUS_OVERDUE]
    ).exists()
    if already_renting:
        messages.warning(request, f'You already have an active rental of "{book.title}".')
        return redirect('book_detail', pk=pk)

    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
    discount_pct = get_discount_pct(profile.reliability_score)
    base_price = book.rental_price
    discount_amount = (base_price * decimal.Decimal(discount_pct) / 100).quantize(decimal.Decimal('0.01'))
    final_price = base_price - discount_amount

    due_date = (timezone.now() + datetime.timedelta(days=14)).date()

    RentalTransaction.objects.create(
        customer=request.user,
        book=book,
        due_date=due_date,
        price_charged=final_price,
        discount_applied=discount_pct,
        status=RentalTransaction.STATUS_ACTIVE,
    )

    book.stock -= 1
    book.save(update_fields=['stock'])

    profile.total_rentals += 1
    profile.save(update_fields=['total_rentals'])

    msg = f'🍯 You rented "{book.title}"! Due back by {due_date.strftime("%d %b %Y")}.'
    if discount_pct > 0:
        msg += f' {discount_pct}% reliability discount applied — you saved ₹{discount_amount}!'
    messages.success(request, msg)
    return redirect('my_library')


@login_required
def return_book(request, rental_id):
    rental = get_object_or_404(RentalTransaction, pk=rental_id, customer=request.user)

    if request.method != 'POST':
        return redirect('my_library')

    if rental.status == RentalTransaction.STATUS_RETURNED:
        messages.warning(request, 'This rental has already been returned.')
        return redirect('my_library')

    today = datetime.date.today()
    rental.return_date = today
    rental.status = RentalTransaction.STATUS_RETURNED
    rental.save()

    # Restore stock
    rental.book.stock += 1
    rental.book.save(update_fields=['stock'])

    # Update reliability score
    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
    if today <= rental.due_date:
        profile.on_time_returns += 1
        messages.success(request, f'📗 Returned "{rental.book.title}" on time! Your reliability score has improved.')
    else:
        profile.late_returns += 1
        days_late = (today - rental.due_date).days
        messages.warning(request, f'⚠️ Returned "{rental.book.title}" {days_late} day(s) late. Reliability score updated.')

    profile.recalculate_score()

    messages.info(request, 'Please rate the book you just returned!')
    return redirect('rate_book', book_pk=rental.book.pk)


# ---------------------------------------------------------------------------
# Rating
# ---------------------------------------------------------------------------

@login_required
def rate_book(request, book_pk):
    book = get_object_or_404(Book, pk=book_pk)

    has_returned = RentalTransaction.objects.filter(
        customer=request.user, book=book, status=RentalTransaction.STATUS_RETURNED
    ).exists()

    if not has_returned:
        messages.error(request, 'You can only rate books you have returned.')
        return redirect('book_detail', pk=book_pk)

    if request.method == 'POST':
        rating_val = int(request.POST.get('rating', 0))
        review_text = request.POST.get('review_text', '').strip()

        if rating_val < 1 or rating_val > 5:
            messages.error(request, 'Please provide a rating between 1 and 5.')
            return redirect('rate_book', book_pk=book_pk)

        BookRating.objects.update_or_create(
            customer=request.user,
            book=book,
            defaults={'rating': rating_val, 'review_text': review_text},
        )
        book.update_avg_rating()
        messages.success(request, f'✅ Thank you for rating "{book.title}"!')
        return redirect('book_detail', pk=book_pk)

    existing = BookRating.objects.filter(customer=request.user, book=book).first()
    return render(request, 'catalogue/rate_book.html', {
        'book': book,
        'existing_rating': existing,
    })


# ---------------------------------------------------------------------------
# Wishlist
# ---------------------------------------------------------------------------

@login_required
def toggle_wishlist(request, pk):
    book = get_object_or_404(Book, pk=pk)
    item, created = Wishlist.objects.get_or_create(customer=request.user, book=book)
    if not created:
        item.delete()
        messages.info(request, f'Removed "{book.title}" from your wishlist.')
    else:
        messages.success(request, f'Added "{book.title}" to your wishlist! 📌')

    next_url = request.POST.get('next') or request.GET.get('next') or 'book_detail'
    if next_url == 'book_detail':
        return redirect('book_detail', pk=pk)
    return redirect(next_url)


# ---------------------------------------------------------------------------
# User Dashboard — My Library
# ---------------------------------------------------------------------------

@login_required
def my_library(request):
    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
    today = datetime.date.today()

    # Flag any overdue active rentals first
    RentalTransaction.objects.filter(
        customer=request.user,
        status=RentalTransaction.STATUS_ACTIVE,
        due_date__lt=today
    ).update(status=RentalTransaction.STATUS_OVERDUE)

    active_rentals = RentalTransaction.objects.filter(
        customer=request.user,
        status__in=[RentalTransaction.STATUS_ACTIVE, RentalTransaction.STATUS_OVERDUE]
    ).select_related('book').order_by('due_date')
    past_rentals = RentalTransaction.objects.filter(
        customer=request.user, status=RentalTransaction.STATUS_RETURNED
    ).select_related('book').order_by('-return_date')[:10]
    wishlist = Wishlist.objects.filter(customer=request.user).select_related('book').order_by('-added_on')
    rated_books = BookRating.objects.filter(customer=request.user).select_related('book').order_by('-date_given')

    # Personalised recommendations based on rated books
    recommendations = []
    if rated_books.exists():
        top_book = rated_books.first().book
        recommendations = _get_recommendations(top_book, limit=4)

    return render(request, 'catalogue/my_library.html', {
        'profile': profile,
        'active_rentals': active_rentals,
        'past_rentals': past_rentals,
        'wishlist': wishlist,
        'rated_books': rated_books,
        'recommendations': recommendations,
        'today': today,
    })


# ---------------------------------------------------------------------------
# Shop Administrator Dashboard
# ---------------------------------------------------------------------------

@staff_member_required
def admin_dashboard(request):
    today = datetime.date.today()

    # Sync overdue statuses globally
    RentalTransaction.objects.filter(
        status=RentalTransaction.STATUS_ACTIVE,
        due_date__lt=today
    ).update(status=RentalTransaction.STATUS_OVERDUE)

    total_books = Book.objects.count()
    total_stock = Book.objects.aggregate(total=Sum('stock'))['total'] or 0
    low_stock_books = Book.objects.filter(stock__lte=2).order_by('stock', 'title')[:15]

    active_rentals = RentalTransaction.objects.filter(
        status__in=[RentalTransaction.STATUS_ACTIVE, RentalTransaction.STATUS_OVERDUE]
    ).select_related('customer', 'book').order_by('due_date')

    overdue_count = active_rentals.filter(status=RentalTransaction.STATUS_OVERDUE).count()
    total_revenue = RentalTransaction.objects.aggregate(total=Sum('price_charged'))['total'] or 0

    customer_profiles = CustomerProfile.objects.select_related('user').order_by('-reliability_score', '-total_rentals')
    avg_reliability = customer_profiles.aggregate(avg=Avg('reliability_score'))['avg'] or 50.0

    inv_query = request.GET.get('inv_q', '').strip()
    inventory_books = Book.objects.all()
    if inv_query:
        inventory_books = inventory_books.filter(
            Q(title__icontains=inv_query) | Q(authors__icontains=inv_query) | Q(genre__icontains=inv_query)
        )
    inventory_books = inventory_books.order_by('stock', 'title')[:25]

    return render(request, 'catalogue/admin_dashboard.html', {
        'total_books': total_books,
        'total_stock': total_stock,
        'low_stock_books': low_stock_books,
        'active_rentals': active_rentals,
        'overdue_count': overdue_count,
        'total_revenue': total_revenue,
        'customer_profiles': customer_profiles,
        'avg_reliability': round(avg_reliability, 1),
        'inventory_books': inventory_books,
        'inv_query': inv_query,
        'today': today,
    })


@staff_member_required
def admin_return_book(request, rental_id):
    if request.method != 'POST':
        return redirect('admin_dashboard')

    rental = get_object_or_404(RentalTransaction, pk=rental_id)
    if rental.status == RentalTransaction.STATUS_RETURNED:
        messages.warning(request, 'This rental is already marked as returned.')
        return redirect('admin_dashboard')

    today = datetime.date.today()
    rental.return_date = today
    rental.status = RentalTransaction.STATUS_RETURNED
    rental.save()

    rental.book.stock += 1
    rental.book.save(update_fields=['stock'])

    profile, _ = CustomerProfile.objects.get_or_create(user=rental.customer)
    if today <= rental.due_date:
        profile.on_time_returns += 1
        messages.success(
            request,
            f'Marked "{rental.book.title}" returned on time for {rental.customer.username}. Reliability score updated.'
        )
    else:
        profile.late_returns += 1
        days_late = (today - rental.due_date).days
        messages.warning(
            request,
            f'Marked "{rental.book.title}" returned ({days_late} day(s) late) for {rental.customer.username}. Reliability score updated.'
        )
    profile.recalculate_score()
    return redirect('admin_dashboard')


@staff_member_required
def admin_add_book(request):
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        authors = request.POST.get('authors', 'Unknown').strip() or 'Unknown'
        genre = request.POST.get('genre', 'General').strip() or 'General'
        description = request.POST.get('description', '').strip()
        cover_url = request.POST.get('cover_url', '').strip() or None
        try:
            rental_price = decimal.Decimal(request.POST.get('rental_price', '50.00'))
            stock = max(0, int(request.POST.get('stock', '5')))
        except (decimal.InvalidOperation, ValueError):
            messages.error(request, 'Invalid price or stock value.')
            return redirect('admin_dashboard')

        if not title:
            messages.error(request, 'Book title is required.')
            return redirect('admin_dashboard')

        Book.objects.create(
            title=title,
            authors=authors,
            genre=genre,
            description=description,
            cover_url=cover_url,
            rental_price=rental_price,
            stock=stock,
        )
        messages.success(request, f'📚 Added "{title}" to the inventory!')
    return redirect('admin_dashboard')


@staff_member_required
def admin_update_book(request, pk):
    if request.method == 'POST':
        book = get_object_or_404(Book, pk=pk)
        try:
            book.stock = max(0, int(request.POST.get('stock', book.stock)))
            book.rental_price = decimal.Decimal(request.POST.get('rental_price', book.rental_price))
            book.save(update_fields=['stock', 'rental_price'])
            messages.success(request, f'Updated inventory for "{book.title}".')
        except (decimal.InvalidOperation, ValueError):
            messages.error(request, 'Invalid stock or price value.')
    return redirect('admin_dashboard')


# ---------------------------------------------------------------------------
# API: Autocomplete search
# ---------------------------------------------------------------------------

def api_search(request):
    query = request.GET.get('q', '').strip()
    search_by = request.GET.get('search_by', 'all').strip()

    if not query or len(query) < 2:
        return JsonResponse({'results': []})

    terms = query.split()
    q_filter = Q()
    if search_by == 'title':
        for term in terms:
            q_filter &= Q(title__icontains=term)
    elif search_by == 'author':
        for term in terms:
            q_filter &= Q(authors__icontains=term)
    elif search_by == 'genre':
        for term in terms:
            q_filter &= Q(genre__icontains=term)
    else:
        for term in terms:
            q_filter &= (Q(title__icontains=term) | Q(authors__icontains=term) | Q(genre__icontains=term))

    books = Book.objects.filter(q_filter)[:7]
    data = [
        {
            'id': b.id,
            'title': b.title,
            'authors': b.authors,
            'genre': b.genre,
            'cover_url': b.cover_url or '',
            'price': str(b.rental_price),
            'rating': b.goodreads_rating,
        }
        for b in books
    ]
    return JsonResponse({'results': data})
