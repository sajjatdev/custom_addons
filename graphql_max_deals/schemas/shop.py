# -*- coding: utf-8 -*-
# Copyright 2024 ERPGAP/PROMPTEQUATION LDA
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).
import logging
import graphene
from odoo.addons.graphql_max_deals.schemas.objects import Order, Partner, Product
from odoo.addons.website_mass_mailing.controllers.main import MassMailController
from odoo.http import request

_logger = logging.getLogger(__name__)

class Cart(graphene.Interface):
    order = graphene.Field(Order)
    frequently_bought_together = graphene.List(Product)


class CartData(graphene.ObjectType):
    class Meta:
        interfaces = (Cart,)


class SetShippingData(graphene.ObjectType):
    status = graphene.Boolean()
    message = graphene.String()


class DefaultShippingMethod(graphene.ObjectType):

    defaultSetShipping = graphene.Field(SetShippingData)
    

    @staticmethod
    def resolve_defaultSetShipping(self, info):
        env = info.context["env"]
        website = env['website'].get_current_website()
        order = website.sale_get_order(force_create=1)

        aramex_carrier = env['delivery.carrier'].sudo().search([
            ('delivery_type', '=', 'aramex')
        ], limit=1)

        if aramex_carrier:
            _logger.info(f"delivery {aramex_carrier.id}")
            status = order._check_carrier_quotation(force_carrier_id=aramex_carrier.id)
            _logger.info(f"delivery status {status}")

            return {"status":True,"message":"Method of Success Set Shipping"}
        else:
            return {"status":False, "message": "There was a problem. Try again."}


class ShoppingCartQuery(graphene.ObjectType):
    cart = graphene.Field(
        Cart,
        isCheckout = graphene.Boolean(default_value=False),
        lang = graphene.String(default_value="en_US")
    )

    @staticmethod
    def resolve_cart(self, info,isCheckout,lang):
        env = info.context["env"]
        website = env['website'].with_context(lang=lang).get_current_website()
        order = website.with_context(lang=lang).sale_get_order(force_create=True)
        fbt = None

        if order and order.carrier_id:
            if not isCheckout:
                order._remove_delivery_line()

        if order and order.state != 'draft':
            request.session['sale_order_id'] = None
            order = website.sale_get_order(force_create=True)
        if order:
            order.order_line.filtered(lambda l: not l.product_id.active).unlink()

            # User
            user = env['res.users'].sudo().with_context(lang=lang).search([('id', '=', env.uid)], limit=1)
            # When Cart is created by one Public User
            if not user:
                user = env.user

            # Update SO
            # order._update_sale_order(website, user)

            fbt = order.\
                mapped('order_line').\
                mapped('product_id').\
                mapped('product_tmpl_id').\
                frequently_bought_together_ids.\
                sorted(key=lambda r: r.qty, reverse=True)
            fbt = fbt.mapped('related_product_id')

            

        return CartData(order=order, frequently_bought_together=fbt)


class CartClear(graphene.Mutation):
    Output = Order

    @staticmethod
    def mutate(self, info):
        env = info.context["env"]
        website = env['website'].get_current_website()
        order = website.sale_get_order(force_create=1)
        order.order_line.sudo().unlink()
        return order


class SetShippingMethod(graphene.Mutation):
    class Arguments:
        shipping_method_id = graphene.Int(required=True)

    Output = CartData

    @staticmethod
    def mutate(self, info, shipping_method_id):
        env = info.context["env"]
        website = env['website'].get_current_website()
        order = website.sale_get_order(force_create=1)

        order._check_carrier_quotation(force_carrier_id=shipping_method_id)

        return CartData(order=order)

# ---------------------------------------------------#
#      Additional Mutations that can be useful       #
# ---------------------------------------------------#

class ProductInput(graphene.InputObjectType):
    id = graphene.Int(required=True)
    quantity = graphene.Int(required=True)


class CartLineInput(graphene.InputObjectType):
    id = graphene.Int(required=True)
    quantity = graphene.Int(required=True)


class CartAddMultipleItems(graphene.Mutation):
    class Arguments:
        products = graphene.List(ProductInput, default_value={}, required=True)

    Output = CartData

    @staticmethod
    def mutate(self, info, products):
        env = info.context["env"]
        website = env['website'].get_current_website()
        order = website.sale_get_order(force_create=1)
        # Forcing the website_id to be passed to the Order
        order.write({'website_id': website.id})

        for product in products:
            product_id = product['id']
            quantity = product['quantity']
            order._cart_update(product_id=product_id, add_qty=quantity)


        return CartData(order=order)


class CartUpdateMultipleItems(graphene.Mutation):
    class Arguments:
        lines = graphene.List(CartLineInput, default_value={}, required=True)

    Output = CartData

    @staticmethod
    def mutate(self, info, lines):
        env = info.context["env"]
        website = env['website'].get_current_website()
        order = website.sale_get_order(force_create=1)
        for line in lines:
            line_id = line['id']
            quantity = line['quantity']
            line = order.order_line.filtered(lambda rec: rec.id == line_id)
            # Reset Warning Stock Message always before a new update
            line.shop_warning = ""
            order._cart_update(product_id=line.product_id.id, line_id=line.id, set_qty=quantity)
        

        return CartData(order=order)


class CartRemoveMultipleItems(graphene.Mutation):
    class Arguments:
        line_ids = graphene.List(graphene.Int, required=True)

    Output = CartData

    @staticmethod
    def mutate(self, info, line_ids):
        env = info.context["env"]
        website = env['website'].get_current_website()
        order = website.sale_get_order(force_create=1)
        for line_id in line_ids:
            line = order.order_line.filtered(lambda rec: rec.id == line_id)
            line.unlink()
            
        return CartData(order=order)


class CreateUpdatePartner(graphene.Mutation):
    class Arguments:
        name = graphene.String(required=True)
        email = graphene.String(required=True)
        subscribe_newsletter = graphene.Boolean(required=True)
        phone = graphene.String()
        mobile = graphene.String()

    Output = Partner

    @staticmethod
    def mutate(self, info, name, email, subscribe_newsletter, phone=False, mobile=False):
        env = info.context['env']
        website = env['website'].get_current_website()
        order = website.sale_get_order(force_create=1)

        data = {
            'name': name,
            'email': email,
        }
        if phone:
            data['phone'] = phone
        if mobile:
            data['mobile'] = mobile

        partner = order.partner_id

        # Is public user
        if partner.id == website.user_id.sudo().partner_id.id:
            partner = env['res.partner'].sudo().create(data)

            order.write({
                'partner_id': partner.id,
                'partner_invoice_id': partner.id,
                'partner_shipping_id': partner.id,
            })
        else:
            partner.write(data)

        # Subscribe to newsletter
        if subscribe_newsletter:
            if website.vsf_mailing_list_id:
                MassMailController().subscribe(website.vsf_mailing_list_id.id, email, 'email')

        return partner


class ShopMutation(graphene.ObjectType):
    cart_clear = CartClear.Field(description="Cart Clear")
    cart_add_multiple_items = CartAddMultipleItems.Field(description="Add Multiple Items")
    cart_update_multiple_items = CartUpdateMultipleItems.Field(description="Update Multiple Items")
    cart_remove_multiple_items = CartRemoveMultipleItems.Field(description="Remove Multiple Items")
    set_shipping_method = SetShippingMethod.Field(description="Set Shipping Method on Cart")
    create_update_partner = CreateUpdatePartner.Field(description="Create or update a partner for guest checkout")
