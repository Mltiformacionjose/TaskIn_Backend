"""Identificadores que llegan a la API (paso 2 de seguridad, 2026-11-27).

Las claves de las tablas son `integer` de PostgreSQL (hasta 2 147 483 647).
Un número mayor llegaba a la base y PostgreSQL respondía «entero fuera de
rango», que la API convertía en un 500. Con estos tipos, cualquier
identificador fuera de 1..2 147 483 647 se rechaza con 422 antes de consultar
la base, en la ruta, en la consulta (?task_id=) y en el cuerpo.
"""

from typing import Annotated

from fastapi import Path, Query
from pydantic import Field

MAX_DB_ID = 2_147_483_647

PathId = Annotated[int, Path(ge=1, le=MAX_DB_ID)]
QueryId = Annotated[int, Query(ge=1, le=MAX_DB_ID)]
BodyId = Annotated[int, Field(ge=1, le=MAX_DB_ID)]
