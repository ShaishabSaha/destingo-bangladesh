from django.urls import path

from . import views

app_name = "passes"
urlpatterns = [
    path("", views.plans, name="plans"),
    path("buy/<int:plan_id>/", views.buy, name="buy"),
    path("mine/", views.my_passes, name="mine"),
    path("mine/<int:pk>/", views.detail, name="detail"),
]
