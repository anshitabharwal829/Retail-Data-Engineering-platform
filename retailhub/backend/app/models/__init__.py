# Import every model here so Alembic can see it
from app.models.account import Address, AddressLabel, Wallet
from app.models.base import Base
from app.models.cart import Cart, CartItem, CartStatus
from app.models.catalog import (
    Category,
    ChangeType,
    InventoryLog,
    Product,
    ProductImage,
    ProductVariant,
    ReferenceType,
)
from app.models.engagement import (
    Notification,
    NotificationType,
    Review,
    ReviewHelpfulVote,
    WishlistItem,
)
from app.models.events import DeviceType, PageType, PageView, SearchLog, SiteSetting
from app.models.order import (
    Coupon,
    CouponUsage,
    DiscountType,
    Order,
    OrderItem,
    OrderSequence,
    OrderStatus,
    OrderStatusHistory,
    PaymentMethod,
    PaymentStatus,
)
from app.models.user import User, UserRole

__all__ = [
    "Address", "AddressLabel", "Base", "Cart", "CartItem", "CartStatus", "Category",
    "ChangeType", "Coupon", "CouponUsage", "DiscountType", "InventoryLog", "Order",
    "OrderItem", "OrderSequence", "OrderStatus", "OrderStatusHistory", "PaymentMethod",
    "PaymentStatus", "Product", "ProductImage", "ProductVariant", "ReferenceType",
    "User", "UserRole", "Wallet", "Notification", "NotificationType", "Review",
    "ReviewHelpfulVote", "WishlistItem", "DeviceType", "PageType", "PageView", "SearchLog",
    "SiteSetting",
]
