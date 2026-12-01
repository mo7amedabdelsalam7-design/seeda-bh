"""Optional dedicated price worker (requires shared PostgreSQL in production)."""
import os
import signal
import time
import logging
import threading
os.environ['SEEDA_TELEGRAM_POLL']='0'  # only the web service receives bot updates
os.environ['SEEDA_MONITOR_MODE']='external'
import app

stop = threading.Event()

def main():
    if not app.is_pg():
        raise RuntimeError('Separate worker needs the same PostgreSQL DATABASE_URL as the web service.')
    logging.basicConfig(level=logging.INFO)
    app.ensure_db_ready()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    while not stop.is_set():
        try:
            stats=app.run_price_monitoring_cycle()
            logging.info('Price monitor: %s',stats)
        except Exception:
            logging.exception('Price monitoring failed')
        stop.wait(max(60,app.PRICE_CHECK_INTERVAL_SECONDS))

if __name__=='__main__':
    main()
