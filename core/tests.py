import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from django.contrib.auth import get_user_model

User = get_user_model()

@pytest.fixture
def api_client():
    return APIClient()

@pytest.fixture
def create_user(db):
    def make_user(**kwargs):
        return User.objects.create_user(**kwargs)
    return make_user

@pytest.mark.django_db
def test_register_user(api_client):
    url = reverse('auth_register')
    data = {
        'username': 'testuser',
        'email': 'test@example.com',
        'password': 'strongpassword123',
        'role': 'CANDIDATE'
    }
    response = api_client.post(url, data, format='json')
    assert response.status_code == 201
    assert response.data['username'] == 'testuser'

@pytest.mark.django_db
def test_login_user(api_client, create_user):
    create_user(username='testlogin', password='testpassword123')
    url = reverse('token_obtain_pair')
    data = {
        'username': 'testlogin',
        'password': 'testpassword123'
    }
    response = api_client.post(url, data, format='json')
    assert response.status_code == 200
    assert 'access' in response.data
