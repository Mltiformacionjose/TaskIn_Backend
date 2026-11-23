"""Router raíz de la API: reúne los routers de cada módulo bajo /api/v1.

Cada módulo (auth, lists, tasks...) se añade aquí con include_router a
medida que se implementa.
"""

from fastapi import APIRouter

api_router = APIRouter()
