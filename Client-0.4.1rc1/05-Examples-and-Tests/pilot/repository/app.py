"""A small existing loan application. It has no LPA integration initially."""
from copy import deepcopy


def save_draft(application):
    if not application.get('application_id') or not application.get('borrowers'):
        raise ValueError('Application identifier and borrowers are required')
    return {'status': 'draft', 'application': deepcopy(application)}


def assess(application, integration):
    return {'status': 'not_connected'}
