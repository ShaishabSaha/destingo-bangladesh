from django.urls import path

from . import views

app_name = "feedback"
urlpatterns = [
    path("new/", views.submit, name="new"),
    path("mine/", views.mine, name="mine"),
    path("company/", views.company_list, name="company_list"),
    path("company/<int:pk>/", views.respond, name="respond"),
]
