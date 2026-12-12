"""URL routes."""
from django.contrib import admin
from django.urls import path

from catalog import views

urlpatterns = [
    path('', views.categories, name='categories'),
    path('category/<int:category_id>/', views.listing, name='listing'),
    path('video/<int:video_id>/', views.video, name='video'),
    path('search/', views.search, name='search'),
    path('admin/', admin.site.urls),
]
