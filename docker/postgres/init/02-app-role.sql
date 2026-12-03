-- Rol con permisos mínimos para la API (SECURITY.md A20). Solo se ejecuta al crear el volumen.
-- Los permisos sobre las tablas los da la migración inicial (migrations/versions/0001_esquema_inicial.py).
\getenv app_user POSTGRES_APP_USER
\getenv app_password POSTGRES_APP_PASSWORD
CREATE ROLE :"app_user" LOGIN PASSWORD :'app_password';
