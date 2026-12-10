"""Customer Storage Grid Analyzer entry point: starts the local analysis server and opens the desktop window
(falls back to the default web browser when the desktop window is not available)."""
import os, sys, multiprocessing, time, webbrowser

if __name__ == '__main__':
    multiprocessing.freeze_support()
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from dpa import server, paths
    srv, port = server.start(int(os.environ.get('DPA_PORT', '0')))
    url = f'http://127.0.0.1:{port}/'
    mode = os.environ.get('DPA_UI', 'window')
    if '--browser' in sys.argv: mode = 'browser'
    if '--server' in sys.argv: mode = 'server'
    if mode == 'window':
        try:
            import webview
            w = webview.create_window(f'Customer Storage Grid Analyzer {paths.VERSION}', url, width=1440, height=920, min_size=(1100, 700))
            server.WINDOW[0] = w
            webview.start()
            sys.exit(0)
        except Exception as e:
            print('desktop window not available:', e, '- opening the web browser instead')
            mode = 'browser'
    print('Customer Storage Grid Analyzer running at', url, flush=True)
    if mode == 'browser': webbrowser.open(url)
    try:
        while True: time.sleep(3600)
    except KeyboardInterrupt:
        pass
