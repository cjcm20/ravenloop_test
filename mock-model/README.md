# Modelo simulado

- `model_interface.py`: contrato que debe cumplir cualquier proveedor.
- `mock_model.py`: implementacion determinista, sin red ni claves.
- `mock_server.py`: la misma logica por HTTP (puerto 9000) para usarla desde cualquier lenguaje.

Ejemplo:

    curl -s localhost:9000/v1/extract -H 'Content-Type: application/json' -d '{"text":"Cuervo Azul usa LoboGris desde 203.0.113.45"}'

Es una simulacion simple. No sustituye a un modelo real; sirve para que tu servicio funcione sin conexion y los resultados sean reproducibles.
