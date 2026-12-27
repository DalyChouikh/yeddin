# ruff: noqa
"""A program whose window is a web page: python web_view.py URL"""
import sys, webview

webview.create_window("page", sys.argv[1], width=1000, height=720, x=0, y=0)
webview.start()
