# sales/reports/hub/urls.py
from django.contrib import admin
from django.urls import path

from . import views

urlpatterns = [
    path("", admin.site.admin_view(views.hub_view), name="reports_hub"),
    path("sku/", admin.site.admin_view(views.sku_view), name="reports_sku"),
    path("returns/", admin.site.admin_view(views.returns_view), name="reports_returns"),
    path("cash/", admin.site.admin_view(views.cash_view), name="reports_cash"),
    path("agents/", admin.site.admin_view(views.agents_view), name="reports_agents"),
    path("annual/", admin.site.admin_view(views.annual_view), name="reports_annual"),
]
