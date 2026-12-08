# Bot de noticias NFL para Telegram

Cada 15 minutos, GitHub Actions lee las noticias de la NFL (ESPN, Pro Football Talk, CBS, Yahoo y Fox).
Se queda con las que pasan el filtro de `filtro.json` (polémica, lesiones, despidos y fichajes, dinero,
récords y famosos; nunca apuestas). Traduce el titular al español y lo manda a Telegram.

- Cambiar qué noticias llegan: editar `filtro.json`.
- Probar en local: `python bot.py --simular`.
- Secretos del repositorio: `TELEGRAM_TOKEN` y `TELEGRAM_CHAT_ID`.
