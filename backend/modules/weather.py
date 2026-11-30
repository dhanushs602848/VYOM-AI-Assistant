"""
VYOM Weather Module – OpenWeatherMap integration with graceful degradation.
"""
import os
import requests
from typing import Optional


class WeatherModule:

    BASE_URL = 'https://api.openweathermap.org/data/2.5/weather'

    @staticmethod
    def get_weather(city: str = None) -> dict:
        from backend.database.db_manager import db
        db_key = (db.get_setting('OPENWEATHER_API_KEY') or '').strip()
        env_key = os.getenv('OPENWEATHER_API_KEY', '').strip()
        api_key = db_key if (db_key and db_key != 'your_openweathermap_api_key_here') else env_key
        if not api_key or api_key == 'your_openweathermap_api_key_here':
            return {
                'available': False,
                'error': 'No API key configured',
                'message': 'Configure OPENWEATHER_API_KEY in Settings to enable weather.'
            }

        city = city or os.getenv('DEFAULT_CITY', 'Bangalore')

        try:
            response = requests.get(
                WeatherModule.BASE_URL,
                params={'q': city, 'appid': api_key, 'units': 'metric'},
                timeout=5
            )
            response.raise_for_status()
            data = response.json()
            return {
                'available': True,
                'city': data['name'],
                'country': data['sys']['country'],
                'temp': round(data['main']['temp']),
                'feels_like': round(data['main']['feels_like']),
                'description': data['weather'][0]['description'].title(),
                'icon': data['weather'][0]['icon'],
                'humidity': data['main']['humidity'],
                'wind_speed': data['wind']['speed'],
            }
        except requests.exceptions.ConnectionError:
            return {'available': False, 'error': 'Network unavailable'}
        except requests.exceptions.HTTPError as e:
            if '401' in str(e):
                return {'available': False, 'error': 'Invalid API key'}
            return {'available': False, 'error': str(e)}
        except Exception as e:
            return {'available': False, 'error': str(e)}
