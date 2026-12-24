from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import NewestFirstPagination

from . import services
from .models import Transaction
from .serializers import TransactionSerializer, WalletSerializer


class WalletView(APIView):
    @extend_schema(responses=WalletSerializer, description="Balance in somoni.")
    def get(self, request):
        balance = services.get_balance(request.user)
        return Response(WalletSerializer({"balance": balance}).data)


class TransactionListView(generics.ListAPIView):
    """My operations. Positive amount: money in, negative: money out."""

    serializer_class = TransactionSerializer
    pagination_class = NewestFirstPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Transaction.objects.none()
        return Transaction.objects.filter(user=self.request.user)
