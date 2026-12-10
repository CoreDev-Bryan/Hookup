from django.urls import path

from . import views

urlpatterns = [
    path("<int:pk>/", views.OverviewView.as_view(), name="trading-test"),
    path("<int:pk>/start/", views.StartView.as_view(), name="trading-test-start"),
    path("<int:pk>/runs/<int:order>/", views.RunView.as_view(), name="trading-test-run"),
    path("<int:pk>/runs/<int:order>/history/", views.HistoryView.as_view(), name="trading-test-history"),
    path("<int:pk>/runs/<int:order>/begin/", views.BeginRunView.as_view(), name="trading-test-begin"),
    path("<int:pk>/runs/<int:order>/order/", views.OrderView.as_view(), name="trading-test-order"),
    path("<int:pk>/runs/<int:order>/modify/", views.ModifyView.as_view(), name="trading-test-modify"),
    path("<int:pk>/runs/<int:order>/close/", views.CloseView.as_view(), name="trading-test-close"),
    path("<int:pk>/questions/", views.QuestionsView.as_view(), name="trading-test-questions"),
    path("<int:pk>/submit/", views.SubmitView.as_view(), name="trading-test-submit"),
]
