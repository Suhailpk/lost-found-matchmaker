from django.urls import path

from . import api

urlpatterns = [
    path("search/", api.matching_search, name="matching-search"),
]
