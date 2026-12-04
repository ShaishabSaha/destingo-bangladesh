from django.urls import path

from . import views

app_name = "tickets"
urlpatterns = [
    path("scan/", views.scan, name="scan"),
    path("board/<str:token>/", views.board, name="board"),
    path("history/", views.history, name="history"),
    path("verify/", views.verify, name="verify"),
    path("verify/<str:reference>/", views.verify, name="verify_ref"),
    path("t/<str:reference>/", views.detail, name="detail"),
]
