"""URL routes."""
from django.contrib import admin
from django.urls import path

from catalog import api, views

urlpatterns = [
    path('', views.categories, name='categories'),
    path('category/<int:category_id>/', views.listing, name='listing'),
    path('video/<int:video_id>/', views.video, name='video'),
    path('search/', views.search, name='search'),
    path('api/categories/', api.categories, name='api_categories'),
    path('api/known-ids/', api.known_ids, name='api_known_ids'),
    path('api/videos/', api.upload_videos, name='api_upload_videos'),
    path('admin/', admin.site.urls),
]
