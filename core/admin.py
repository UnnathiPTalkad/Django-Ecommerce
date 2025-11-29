from django.contrib import admin
from .models import (
    Category, Item, OrderItem, Order,
    BillingAddress, Payment, Coupon, Refund, Slide
)

# Use the ManyToMany through model for Order.items so Django can inline properly
class OrderItemsThroughInline(admin.TabularInline):
    model = Order.items.through
    extra = 0
    # show the related OrderItem instance (the through model links order <-> orderitem)
    # If you want nicer columns, you can create read-only helper fields later.
    # leave readonly_fields empty for now so rows show normally.


class OrderAdmin(admin.ModelAdmin):
    list_display = (
        'user',
        'ordered',
        'being_delivered',
        'received',
        'refund_requested',
        'refund_granted',
        'billing_address',
        'payment',
        'coupon'
    )
    list_filter = (
        'ordered',
        'being_delivered',
        'received',
        'refund_requested',
        'refund_granted'
    )
    search_fields = ('user__username', 'ref_code')
    inlines = [OrderItemsThroughInline]


class CategoryAdmin(admin.ModelAdmin):
    list_display = ['title', 'is_active']
    prepopulated_fields = {"slug": ("title",)}


class ItemAdmin(admin.ModelAdmin):
    list_display = ['title', 'category']
    prepopulated_fields = {"slug": ("title",)}


class AddressAdmin(admin.ModelAdmin):
    list_display = ['user', 'street_address', 'zip', 'address_type', 'default']


admin.site.register(Category, CategoryAdmin)
admin.site.register(Item, ItemAdmin)
admin.site.register(OrderItem)            # keep OrderItem registered
admin.site.register(Order, OrderAdmin)
admin.site.register(BillingAddress, AddressAdmin)
admin.site.register(Payment)
admin.site.register(Coupon)
admin.site.register(Refund)
admin.site.register(Slide)
