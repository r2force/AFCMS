import unittest

from afcms.legacy import clean_page


class CleanLegacyMarkupTests(unittest.TestCase):
    def test_clean_markup_preserves_text_structure_and_functional_attributes(self):
        source = (
            "<style>p { font-size: 20pt; }</style>\n"
            '<CENTER><FONT size="4" face="Times" color="red" id="chapter">Текст</FONT></CENTER>\n'
            '<table width="90%" cellspacing="5" border="0"><tr><td align="left" rowspan="2">'
            '<legacy-widget><img width="300" height="200" border="0" alt="Подпись" '
            'src="{{ asset_url("images/picture.jpg") }}" STYLE="border: 0"></legacy-widget>'
            "<a href=\"{{ url_for('article-1') }}\">Читать</a>{loadposition toolbar}</td></tr></table>\n"
        )
        expected = (
            '\n<div><span id="chapter">Текст</span></div>\n'
            '<table><tr><td rowspan="2"><img width="300" height="200" alt="Подпись" '
            'src="{{ asset_url("images/picture.jpg") }}"><a href="{{ url_for(\'article-1\') }}">'
            "Читать</a></td></tr></table>\n"
        )
        self.assertEqual(clean_page(source, markdown=True), expected)
        self.assertEqual(clean_page(expected, markdown=True), expected)

    def test_preserves_front_matter_code_and_supported_components(self):
        protected = (
            '---\ntitle: "Пример <font>"\n---\n\n'
            'Параграф с `<p style="color: red">` и `{loadmodule x}`.\n\n'
            '```html\n<font size="4">Образец</font>\n```\n\n'
            '    <p align="left">Образец</p>\n\n'
            '{{ component("callout", text="<font color=red>") }}\n\n'
            '<site-widget data-afcms-component="example">Рабочий виджет</site-widget>\n\n'
        )
        self.assertEqual(
            clean_page(protected + '<p style="color: red">Текст</p>\n', markdown=True),
            protected + "<p>Текст</p>\n",
        )

    def test_normalizes_nbsp_in_text_and_removes_only_legacy_classes(self):
        source = (
            '<div class="item-page"><p class="keep MsoNormal {{ theme }}">'
            "Слово\u00a0к&nbsp;слову&#160;и&#xA0;ещё &amp;nbsp;</p>"
            '<table class="mceVisualAid MsoNormalTable"><tr><td>'
            '<span class="Apple-converted-space">\u00a0</span></td></tr></table></div>\n\n'
            '`<p class="MsoNormal">A\u00a0B&nbsp;</p>`\n'
        )
        expected = (
            '<div class="item-page"><p class="keep {{ theme }}">'
            "Слово к слову и ещё &amp;nbsp;</p>"
            "<table><tr><td> </td></tr></table></div>\n\n"
            '`<p class="MsoNormal">A\u00a0B&nbsp;</p>`\n'
        )
        self.assertEqual(clean_page(source, markdown=True), expected)
        self.assertEqual(clean_page(expected, markdown=True), expected)

    def test_removes_empty_and_duplicate_wrappers_preserving_content(self):
        source = (
            '<div class="item-page">\n<div>\n<div><p><span> </span><br></p></div>\n'
            "<p>А<span> </span>Б <span><span>В</span></span><br><br>Г</p>\n"
            '<p>Повтор</p><p>Повтор</p><p class="poems"> </p>\n'
            '<div id="anchor"></div><span aria-hidden="true"></span>\n'
            "<table><tr><td></td></tr></table><strong> </strong>\n"
            '<div>{{ component("gallery") }}</div>\n'
            "</div>\n</div>\n\n"
            "```html\n<div><div><p></p></div></div>\n```\n"
        )
        expected = (
            '<div class="item-page">\n'
            "<p>А Б <span>В</span></p>\n<p>Г</p>\n"
            '<p>Повтор</p><p>Повтор</p><p class="poems"></p>\n'
            '<div id="anchor"></div><span aria-hidden="true"></span>\n'
            "<table><tr><td></td></tr></table>\n"
            '<div>{{ component("gallery") }}</div>\n'
            "</div>\n\n"
            "```html\n<div><div><p></p></div></div>\n```\n"
        )
        self.assertEqual(clean_page(source, markdown=True), expected)
        self.assertEqual(clean_page(expected, markdown=True), expected)

    def test_replaces_breaks_and_normalizes_quote_entities(self):
        source = (
            '<div class="item-page">\n'
            '<p>&quot;А&quot;<strong>Б<br/>В</strong><br id="here">Г</p>\n'
            '<img alt="Презентация &quot;Родник&quot;" src="photo.png">\n'
            '<img alt="&quot;O\'Neil&quot;" src="photo2.png">\n'
            "</div>\n\n`<br> &quot;`\n"
        )
        expected = (
            '<div class="item-page">\n'
            '<p>"А"<strong>Б</strong></p>\n'
            '<p><strong>В</strong><span id="here"></span></p>\n<p>Г</p>\n'
            '<img alt=\'Презентация "Родник"\' src="photo.png">\n'
            '<img alt="&#34;O\'Neil&#34;" src="photo2.png">\n'
            "</div>\n\n`<br> &quot;`\n"
        )
        self.assertEqual(clean_page(source, markdown=True), expected)
        self.assertEqual(clean_page(expected, markdown=True), expected)

    def test_collapses_redundant_spaces_in_html_text(self):
        source = (
            '<div class="item-page">\n'
            "<p>  Обычный   текст <strong>со\tсловами</strong> <code>А   Б</code>   </p>\n"
            "             </div>\n\n"
            "- Пункт\n  - Подпункт с `А   Б`\n"
        )
        expected = (
            '<div class="item-page">\n'
            "<p>Обычный текст <strong>со словами</strong> <code>А   Б</code></p>\n"
            "</div>\n\n"
            "- Пункт\n  - Подпункт с `А   Б`\n"
        )
        self.assertEqual(clean_page(source, markdown=True), expected)
        self.assertEqual(clean_page(expected, markdown=True), expected)


def test_plain_spacing_and_protected_html_examples():
    source = "Два   слова.\n\n1.  Пункт\n    - Подпункт\n\n<pre><code>&nbsp;  <font>пример</font></code></pre>\n"
    assert clean_page(source, markdown=True) == source.replace(
        "Два   слова.", "Два слова."
    )
