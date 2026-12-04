from django.urls import path

from . import views

app_name = "payments"
urlpatterns = [
    path("wallet/", views.wallet, name="wallet"),
    path("wallet/topup/", views.topup, name="topup"),
    path("callback/success/", views.callback_success, name="cb_success"),
    path("callback/fail/", views.callback_fail, name="cb_fail"),
    path("callback/cancel/", views.callback_cancel, name="cb_cancel"),
    path("callback/ipn/", views.callback_ipn, name="cb_ipn"),
    path("receipt/<path:reference>/", views.receipt, name="receipt"),
]
