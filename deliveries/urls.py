from django.urls import path

from . import views

urlpatterns = [
    path("deliveries", views.DeliveryCreateView.as_view(), name="delivery-create"),
    path("deliveries/<int:pk>", views.DeliveryDetailView.as_view(), name="delivery-detail"),
    path("deliveries/<int:pk>/pickup", views.PickupView.as_view(), name="delivery-pickup"),
    path("deliveries/<int:pk>/handover", views.HandoverView.as_view(), name="delivery-handover"),
    path("deliveries/<int:pk>/location", views.LocationView.as_view(), name="delivery-location"),
    path("track/<str:token>", views.TrackView.as_view(), name="track"),
]
