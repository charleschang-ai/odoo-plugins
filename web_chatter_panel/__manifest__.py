# -*- coding: utf-8 -*-
{
    'name': 'Chatter Panel | Resizable & Collapsible Side Chatter',
    'summary': 'Narrower, draggable and collapsible side chatter on form views',
    'description': """
Odoo 20 places the form chatter as a side panel on wide screens
(>= 1400px) with a 530px minimum width that also grows with the window.

This module wraps that side chatter in a resizable panel:

* initial width 400px (remembered per browser in localStorage),
* drag the left edge to resize (min 320px),
* a toggle button on top collapses/expands the whole discussion area,
  leaving a slim vertical strip on the right to reopen it.

Applies to every form view with a side chatter; below 1400px the
native bottom chatter is left untouched.
""",
    'version': '20.0.1.0.0',
    'category': 'Extra Tools',
    'author': 'Don Shan',
    'maintainer': 'Don Shan',
    'website': '',
    'support': '18438630181@163.com',
    'license': 'LGPL-3',
    'depends': ['mail'],
    'assets': {
        'web.assets_backend': [
            'web_chatter_panel/static/src/form_chatter/siara_chatter_aside.js',
            'web_chatter_panel/static/src/form_chatter/form_compiler_patch.js',
            'web_chatter_panel/static/src/form_chatter/form_renderer_patch.js',
            'web_chatter_panel/static/src/form_chatter/siara_chatter_aside.scss',
        ],
    },
    'installable': True,
    'application': False,
    'images': ['static/description/banner.png'],
    'price': 9,
    'currency': 'USD',
}
