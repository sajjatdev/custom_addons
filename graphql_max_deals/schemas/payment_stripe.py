# -*- coding: utf-8 -*-
# Copyright 2024 ERPGAP/PROMPTEQUATION LDA
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

import graphene
from graphene.types import generic
from graphql import GraphQLError
import json
from odoo.http import request
from odoo import _
from odoo.addons.graphql_max_deals.schemas.objects import (
   StripeCard,StripeInfo
)
from odoo.addons.payment import utils as payment_utils
from odoo.addons.website_sale.controllers.main import PaymentPortal
from odoo.addons.payment_stripe.const import API_VERSION, PROXY_URL
import logging

_logger = logging.getLogger(__name__)

# --------------------------------- #
#           Stripe Payment          #
# --------------------------------- #

class StripeProviderInfoResult(graphene.ObjectType):
    stripe_provider_info = generic.GenericScalar()


class StripeTransactionResult(graphene.ObjectType):
    transaction = generic.GenericScalar()


class StripeGetInlineFormValuesResult(graphene.ObjectType):
    stripe_get_inline_form_values = generic.GenericScalar()

class StripeCardResult(graphene.ObjectType):
    payment_token_info = generic.GenericScalar()


class StripeProviderInfo(graphene.ObjectType):

    stripeProviderInfo = graphene.Field(StripeInfo)

    @staticmethod
    def resolve_stripeProviderInfo(self, info):
        env = info.context["env"]
        PaymentProvider = env['payment.provider'].sudo()
        domain = [
            ('code', '=', 'stripe'),
            ('state', 'in', ['enabled', 'test']),
        ]

        payment_provider = PaymentProvider.search(domain, limit=1)
        if not payment_provider:
            raise GraphQLError(_('Payment Provider does not exist.'))

        if not payment_provider.code == 'stripe':
            raise GraphQLError(_('Payment Provider "Stripe" does not exist.'))


        return StripeInfo(
            id=payment_provider.id,
            state= payment_provider.state,
            publishable_key = payment_provider.stripe_publishable_key,
            api_version = API_VERSION,
            proxy_url = PROXY_URL
        )


# Stripe card list query
class StripeCardQuery(graphene.ObjectType):
    stripeCards = graphene.List(StripeCard)

    @staticmethod
    def resolve_stripeCards(self, info):
        env = info.context["env"]
        PaymentToken = env['payment.token'].sudo()

        user = request.env.user
        if not user:
            raise GraphQLError(_('You have login first'))

        domain = [
            ('partner_id','=',user.partner_id.id)
        ]

        return PaymentToken.search(domain)

class StripeCardDelete(graphene.Mutation):
    class Arguments:
        token_id = graphene.Int(required=True)

    Output = StripeCardResult

    @staticmethod
    def mutate(self, info, token_id):
        env = info.context["env"]
        PaymentToken= env['payment.token'].sudo()

        user = request.env.user
        if not user:
            raise GraphQLError(_('You have login first'))

        paymentTokenExist = PaymentToken.browse(token_id)
        if not paymentTokenExist:
            raise GraphQLError(_('This record was not located.'))

        paymentTokenExist.unlink()
        return StripeCardResult(payment_token_info={'status':True,'message':'Your card has been successfully deleted.'})


class StripeCardSave(graphene.Mutation):
    class Arguments:
        stripe_id = graphene.String(required=True)
        stripe_customer = graphene.String(required=True)
        last4 = graphene.String(required=True)
        brand = graphene.String(required=True)

    Output = StripeCardResult

    @staticmethod
    def mutate(self, info, stripe_id, stripe_customer, last4, brand):

        env = info.context["env"]
        user = request.env.user
        PaymentToken= env['payment.token'].sudo()
        PaymentProvider = env['payment.provider'].sudo()
        PaymentMethod = env['payment.method'].sudo()
        
        domain = [
            ('code', '=', brand),
        ]
        payment_method = PaymentMethod.search(domain, limit=1)
       
        
        payment_provider = PaymentProvider.search([('code', '=', 'Stripe'),], limit=1)

        payment_token = PaymentToken.create({
                'partner_id': user.partner_id.id,
                'provider_id': payment_provider.id if payment_provider else 8,
                'payment_method_id': payment_method.id,
                'provider_ref': stripe_customer,
                'stripe_payment_method': stripe_id,
                'payment_details': last4,
                'active': True
        })


        return StripeCardResult(payment_token_info={"status":True,'token_id':payment_token.id})


class StripeGetInlineFormValues(graphene.Mutation):
    class Arguments:
        provider_id = graphene.Int(required=True)

    Output = StripeGetInlineFormValuesResult

    @staticmethod
    def mutate(self, info, provider_id):
        env = info.context["env"]
        PaymentProvider = env['payment.provider'].sudo()
        website = env['website'].get_current_website()
        order = website.sale_get_order()
        domain = [
            ('id', '=', provider_id),
            ('state', 'in', ['enabled', 'test']),
        ]

        payment_provider = PaymentProvider.search(domain, limit=1)
        if not payment_provider:
            raise GraphQLError(_('Payment Provider does not exist.'))

        if not payment_provider.code == 'stripe':
            raise GraphQLError(_('Payment Provider "Stripe" does not exist.'))

        stripe_get_inline_form_values = payment_provider._stripe_get_inline_form_values(
            amount=order.amount_total,
            currency=order.currency_id,
            partner_id=order.partner_id.id,
            is_validation=True,
            sale_order_id=order.id
        )
        stripe_get_inline_form_values = json.loads(stripe_get_inline_form_values)
        stripe_get_inline_form_values['payment_methods'] = payment_provider.payment_method_ids.mapped('code')
        # Condition to prevent calling the "Affirm" payment_method when the amount is less than 50.00$
        if float(order.amount_total) < 50.00:
            if 'affirm' in stripe_get_inline_form_values['payment_methods']:
                stripe_get_inline_form_values['payment_methods'].remove('affirm')
        return StripeGetInlineFormValuesResult(stripe_get_inline_form_values=stripe_get_inline_form_values)


class StripeTransaction(graphene.Mutation):
    class Arguments:
        provider_id = graphene.Int(required=True)
        token_id = graphene.Int(default_value=None)

    Output = StripeTransactionResult

    @staticmethod
    def mutate(self, info, provider_id, token_id):
        env = info.context["env"]
        PaymentProvider = env['payment.provider'].sudo()
        PaymentTransaction = env['payment.transaction'].sudo()
        website = env['website'].get_current_website()
        order = website.sale_get_order()
        domain = [
            ('id', '=', provider_id),
            ('state', 'in', ['enabled', 'test']),
        ]

        payment_provider = PaymentProvider.search(domain, limit=1)
        payment_method = payment_provider.payment_method_ids[0] if payment_provider.payment_method_ids else None

        if not payment_method:
            raise GraphQLError(_('Payment Method does not exist.'))

        if not payment_provider:
            raise GraphQLError(_('Payment Provider does not exist.'))

        if not payment_provider.code == 'stripe':
            raise GraphQLError(_('Payment Provider "Stripe" does not exist.'))

        # Generate a new access token
        access_token = payment_utils.generate_access_token(order.partner_id.id, order.amount_total, order.currency_id.id)
        order.access_token = access_token
        
        transaction = PaymentPortal().shop_payment_transaction(
            order_id=order.id,
            access_token=order.access_token,
            provider_id=provider_id,
            payment_method_id=payment_method.id,
            token_id=token_id,
            amount=order.amount_total,
            flow='direct' if token_id is None else 'token',
            tokenization_requested=False,
            landing_route='/shop/payment/validate',
        )

        # payment: post-process transactions cronjob run
        cron_job = env['ir.cron'].sudo().browse(13)
        if cron_job.exists():
            cron_job.method_direct_trigger()

        transaction_id = PaymentTransaction.search([('reference', '=', transaction['reference'])], limit=1)

        # Update the field created_on_vsf
        transaction_id.created_on_vsf = True

        if token_id is None:
            
           return StripeTransactionResult(transaction=transaction)  
        else:
            
          return StripeTransactionResult(transaction={'state': transaction_id.state,'invoice_id': transaction_id.invoice_ids[0].id if transaction_id.invoice_ids else None ,**transaction})


class StripePaymentMutation(graphene.ObjectType):
    # stripe_provider_info = StripeProviderInfo.Field(description='Get Stripe Provider Info.')
    stripe_get_inline_form_values = StripeGetInlineFormValues.Field(description='Get Stripe Inline Form Values')
    stripe_transaction = StripeTransaction.Field(description='Create Stripe Transaction')
    stripe_card_save = StripeCardSave.Field(description='Stripe Card Save')
    stripe_card_delete = StripeCardDelete.Field(description='Stripe Card Delete')
