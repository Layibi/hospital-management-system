from django.urls import path

from . import views

app_name = 'lab'

urlpatterns = [
    path('', views.lab_dashboard, name='dashboard'),
    path('reception/', views.reception_queue, name='reception_queue'),
    path('api/catalog/', views.catalog_api, name='catalog_api'),
    path('api/orders/', views.order_create_api, name='order_create_api'),
    path('api/orders/<int:order_id>/', views.order_detail_api, name='order_detail_api'),
    path('api/orders/<int:order_id>/status/', views.order_status_api, name='order_status_api'),
    path('api/orders/<int:order_id>/review/', views.review_order_api, name='review_order_api'),
    path('api/items/<int:item_id>/result/', views.result_api, name='result_api'),
    path('appointment/<int:appointment_id>/request/', views.request_order, name='request_order'),
    path('doctor/request/', views.doctor_order_create, name='doctor_order_create'),
    path('orders/<int:order_id>/review/', views.review_order, name='review_order'),
    path('walk-in/', views.create_walk_in_order, name='create_walk_in_order'),
    path('orders/<int:order_id>/payment/', views.confirm_payment, name='confirm_payment'),
    path('orders/<int:order_id>/collect/', views.collect_sample, name='collect_sample'),
    path('orders/<int:order_id>/complete/', views.complete_order, name='complete_order'),
    path('catalog/', views.catalog_page, name='catalog'),
    path('catalog/add/', views.create_catalog_test, name='catalog_create'),
]
