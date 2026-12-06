# AFCMS — Agent-Friendly CMS

**Архитектура, технические решения и план реализации для AI-агента**

- Проект: **AFCMS** (Agent-Friendly CMS)
- Документ: `AFCMS_ARCHITECTURE_AND_IMPLEMENTATION_PLAN.md`
- Версия архитектуры: `0.1`
- Статус: базовая архитектура согласована; детали реализации уточняются в ходе MVP
- Основной язык документации и диагностик: русский
- Основной язык исходного кода, идентификаторов и API: английский

Следующее изменение поставки описано в [плане перехода на скиллы](AFCMS_SKILLS_PLAN.md). Он задаёт целевую структуру для этапов 6–8. Описание wheel ниже относится к действующей реализации.

---

## 0. Инструкция агенту

Этот документ является исходной спецификацией AFCMS и планом её реализации. При разработке следуй ему как основному архитектурному контракту.

### Порядок работы

1. Сначала изучи текущий репозиторий: структуру, Git status, существующий код, тесты и конфигурацию. Не перезаписывай существующие файлы и не предполагай, что репозиторий пуст.
2. Сопоставь текущее состояние с разделами этого документа. Зафиксируй расхождения и предложи минимальный безопасный план адаптации.
3. Реализуй этапы последовательно. Не начинай следующий крупный этап, пока текущий не имеет работающих тестов и проверяемого результата.
4. Сначала реализуй сквозной минимальный сценарий, затем расширяй функциональность. Не создавай абстракции «на будущее», пока нет конкретного потребителя.
5. Перед добавлением новой возможности сначала найди существующий механизм, который может её решить.
6. Не дублируй контракты в README, Skills и комментариях. Источник истины должен быть один; остальные материалы ссылаются на него или генерируются.
7. После каждого этапа запускай релевантные тесты и проверки. В отчёте указывай команды, результат и известные ограничения.
8. Не добавляй сервер, базу данных или обязательный веб-интерфейс администрирования. Production — только статические файлы.
9. Не выполняй DNS-настройку, настройку пользовательского домена в GitHub Pages и другие действия, требующие доступа к инфраструктуре пользователя. Подготовь инструкции и конфигурацию; внешнюю настройку выполняет владелец сайта.
10. Не меняй публичные контракты без обновления схем, тестов и этого документа.

### Критерий главного архитектурного решения

При выборе между двумя реализациями предпочитай ту, которая уменьшает совокупную стоимость работы агента:

- меньше файлов необходимо прочитать;
- меньше текста нужно загружать в контекст;
- меньше специальных правил нужно запоминать;
- меньше ручных операций нужно выполнять;
- диагностика точнее указывает на источник проблемы;
- повторяемые действия выполняются стандартными средствами AFCMS.

Не оптимизируй только количество строк кода или количество модулей. Простая для разработчика реализация, которая заставляет агента каждый раз изучать множество деталей, не является хорошей реализацией AFCMS.

---

# 1. Концепция и цели

## 1.1. Что такое AFCMS

AFCMS — универсальная **Agent-Friendly Static CMS**. Это Python-пакет для разработки и сборки статических сайтов, которыми в первую очередь управляют AI-агенты через исходники, CLI, машинно-читаемые контракты и автоматизированные проверки.

AFCMS не является традиционной CMS с админ-панелью. Человек может напрямую редактировать Markdown-файлы, менять тексты и изображения. Сложные изменения структуры, дизайна, компонентов, CSS, JavaScript, сборки и публикации выполняет агент.

Git является хранилищем исходников, историей изменений и основным механизмом совместной работы.

## 1.2. Главная цель

Агент должен быстро разобраться в конкретном сайте, потратить минимум токенов на изучение системы и выполнить задачу без необходимости читать весь CMS Core или всю документацию.

Для этого AFCMS должна быть:

- **самоописываемой** — типы контента, компоненты, пути, схемы и команды доступны в машинно-читаемом виде;
- **контрактной** — форматы и интерфейсы однозначно определены;
- **расширяемой** — агент может создавать произвольные страницы, layouts, компоненты, CSS и JS;
- **DRY** — повторяемый код, дизайн и контент выносятся в общие сущности;
- **проверяемой** — ошибки обнаруживаются автоматически и указывают на исходный файл;
- **воспроизводимой** — одинаковые исходники, версии зависимостей и время сборки дают одинаковый результат;
- **статической** — в production публикуются HTML, CSS, JS, изображения, шрифты и другие статические ресурсы.

## 1.3. Что не входит в цели

В базовую архитектуру не входят:

- серверный runtime для опубликованного сайта;
- база данных;
- обязательная CMS-админка;
- обязательный GUI для человека;
- серверные пользовательские сессии и персонализация;
- серверные API, требующие собственного backend;
- ограничение дизайна заранее заданным каталогом блоков;
- автоматическое выполнение агентом DNS-операций или настройка аккаунта GitHub.

Интерактивность браузера допускается: карты, фильтры, поиск, галереи, анимации, клиентская навигация и другие возможности, реализуемые на стороне браузера.

---

# 2. Принятые архитектурные решения

| Область | Решение |
|---|---|
| Назначение | Универсальный движок для разных статических сайтов |
| Модель управления | Agent-first; человек может редактировать простые файлы напрямую |
| Core | Отдельный Python-пакет `afcms` |
| Сайты | Отдельные Git-репозитории, использующие зафиксированную версию Core |
| Контент | Markdown, Markdown + Jinja, HTML + Jinja |
| Шаблонизатор | Jinja2 |
| Markdown parser | `markdown-it-py` |
| Модели и конфигурация | Pydantic v2 + YAML |
| Контракты компонентов | JSON Schema |
| Клиентские стили | CSS |
| Клиентская логика | JavaScript ES Modules |
| Хранилище | Git |
| Encoding | Только UTF-8, без BOM |
| Главная конфигурация сайта | `site.yml` |
| Agent interface | `AGENTS.md`, Skills, CLI и индекс сайта. `codebase-memory` доступен как дополнительный инструмент для работы с кодом (§ 15.1) |
| Проверки | Детерминированные локальные проверки; online checks отдельно |
| Сборка | Собственный Python builder |
| Публикация | GitHub Actions + GitHub Pages |
| Production runtime | Только статические файлы |

### 2.1. Основные принципы

1. **Content / Design / Behavior разделены.** Текст не содержит CSS и JS. Дизайн не содержит копии текстов материалов. Поведение компонентов реализуется отдельно.
2. **Свобода дизайна не ограничивается набором компонентов.** Компоненты помогают повторно использовать код, но агент может создать уникальный layout или полностью индивидуальную HTML-страницу.
3. **Простой формат предпочтительнее сложного.** Для обычной статьи используй `.md`; не добавляй Jinja без необходимости.
4. **Jinja — единый механизм шаблонов.** Не создавать параллельные системы include/macros/snippets без обоснованной причины.
5. **Core не знает предметную область сайта.** Понятия «новость», «музей», «карта» или «видеоролик» принадлежат конкретному сайту, а не универсальному движку.
6. **Все действия проверяемы.** CLI возвращает структурированные ошибки и стабильные коды диагностики.
7. **Полная сборка — первоначальный приоритет.** Инкрементальная сборка добавляется после корректной и воспроизводимой полной сборки.

---

# 3. Три формата страниц

Формат определяется расширением исходного файла.

## 3.1. Обычный Markdown — `.md`

Основной формат статей и простых страниц.

- Содержит Front Matter и обычный Markdown.
- Jinja в файле не исполняется.
- Layout выбирается через метаданные или настройки сайта.
- Общие CSS, шрифты, header, footer, навигация и другие элементы подключает layout.
- Сложные интерактивные вставки добавляются через отдельные шаблоны страниц или компоненты на уровне layout/страницы, а не через исполнение кода внутри `.md`.

Пример:

```markdown
---
id: article-city-history
title: История города
description: История возникновения и развития города.
layout: article
status: published
visibility: public
---

# История города

Обычный Markdown-текст.

## Первые поселения

Описание...
```

## 3.2. Markdown + Jinja — `.md.j2`

Для страниц, где Markdown должен сочетаться с данными, циклами, условиями, макросами или компонентами.

- Jinja выполняется до Markdown-парсера.
- Разрешены Jinja macros, imports, includes, filters и разрешённые AFCMS-функции.
- Jinja macros могут формировать Markdown.
- HTML компонентов вставляется через контролируемый механизм компонентов.
- По умолчанию произвольный raw HTML из Markdown не разрешается. Его включение должно быть явным и проверяемым.

Пример:

```jinja
---
id: page-places
title: Интересные места
layout: page
status: published
visibility: public
metadata:
  gallery:
    - src: images/park.webp
      alt: Вид на городской парк
---

# Интересные места

{% for place in collections.places %}
- [{{ place.title | md_escape }}]({{ url_for(place.id) }})
{% endfor %}

{{ component("gallery", images=page.metadata.gallery) }}
```

Для корректной обработки HTML компонентов рекомендуется механизм opaque placeholders: `component()` регистрирует компонент и возвращает специальный токен; Markdown renderer преобразует Markdown, после чего токен заменяется безопасно отрендеренным HTML компонента. Это позволяет не включать произвольный HTML в Markdown parser ради вставки компонентов.

Если выяснится, что этот подход чрезмерно усложняет inline-компоненты, сначала поддержать block-компоненты, а inline-вставки добавлять отдельным этапом.

## 3.3. HTML + Jinja — `.html.j2`

Для специальных страниц, сложной композиции и полностью индивидуального дизайна.

- Агент контролирует всю HTML-структуру.
- Разрешены Jinja inheritance, includes, macros и компоненты.
- Страница может наследовать общий layout через `extends` либо формировать полный HTML-документ самостоятельно.
- Разрешены собственные CSS и JS.
- HTML-шаблоны считаются доверенным исходным кодом репозитория.

Пример:

```jinja
---
id: page-interactive-map
title: Интерактивная карта
status: published
visibility: public
---

{% extends "layouts/base.html.j2" %}

{% block content %}
<section class="special-map-page">
    <h1>{{ page.title }}</h1>
    {{ component("interactive-map", collection="places") }}
</section>
{% endblock %}
```

## 3.4. Сводная таблица

| Возможность | `.md` | `.md.j2` | `.html.j2` |
|---|:---:|:---:|:---:|
| Markdown | Да | Да | Нет |
| Jinja | Нет | Да | Да |
| Jinja macros/includes | Нет | Да | Да |
| Компоненты | Через layout/специальный template | Да | Да |
| Свободный HTML | По умолчанию нет | Только явно разрешённый | Да |
| Собственные CSS/JS | Через layout/компоненты | Через компоненты/страничные зависимости | Да |
| Уникальная структура страницы | Ограничена выбранным layout | Частично | Полностью |

Агент обязан выбирать самый простой формат, который решает задачу. Не превращать обычные статьи в `.md.j2` или `.html.j2` без причины.

---

# 4. Jinja и DRY

Jinja используется как единый шаблонизатор.

| Механизм Jinja | Назначение AFCMS |
|---|---|
| `extends` | Наследование layouts |
| `include` | Подключение partials и snippets представления |
| `import` | Подключение библиотек macros |
| `macro` | Повторно используемые HTML/Markdown-фрагменты |
| filters | Форматирование и преобразование данных |
| tests | Проверки условий в шаблонах |

Рекомендуемая структура:

```text
design/
  layouts/       # Каркас страниц
  partials/      # Header, footer, breadcrumbs и другие фрагменты
  macros/        # Jinja macro libraries
  tokens/        # Design tokens

content/
  snippets/      # Переиспользуемые фрагменты содержания

components/
  <component>/   # Самостоятельные визуальные/функциональные модули
```

`design/partials` и `content/snippets` — разные сущности. Первое содержит код представления, второе — повторно используемый контент.

Не создавать отдельную сложную систему snippets, если это можно выразить обычным Jinja include или macro. Контентные snippets должны иметь понятный контракт включения и проверяться на существование.

## 4.1. Два Jinja environment

Нужно предусмотреть отдельные настройки окружения:

- Markdown environment: генерирует Markdown; autoescape для HTML не применяется как к HTML-документу; неопределённые переменные приводят к диагностике.
- HTML environment: autoescape включён; HTML-шаблоны используют безопасные типизированные значения и явное включение доверенного HTML.

Для обоих окружений:

- `StrictUndefined`;
- ограниченный набор глобальных функций и filters;
- собственный loader с контролем путей;
- запрет доступа к произвольным Python-модулям из шаблонов;
- понятные ошибки с указанием исходного шаблона и строки, если её можно определить.

Jinja-шаблоны — доверенный код репозитория, а не пользовательский текст из внешнего источника. Sandbox не является заменой этой модели доверия.

---

# 5. Конфигурация сайта и Single Source of Truth

В корне каждого сайта находится единственный основной конфигурационный файл `site.yml`.

Пример начального контракта:

```yaml
cms:
  version: 1

site:
  name: "Example Website"
  description: "Description of website"
  base_url: "https://example.com"
  language: "ru"
  timezone: "Europe/Moscow"
  default_layout: "article"

paths:
  content: "content"
  data: "data"
  design: "design"
  components: "components"
  assets: "assets"
  static: "static"
  output: ".build/site"

build:
  trailing_slash: true
  fingerprint_assets: true

publishing:
  default_status: "draft"
  scheduler_enabled: true

seo:
  sitemap: true
  robots: true
  rss: true
  json_ld: true
```

Это базовый пример, а не окончательная JSON/Pydantic-схема. Любое новое поле сначала добавляется в схему конфигурации и тесты.

## 5.1. Домен и base URL

`site.base_url` — единственный источник истины о публичном URL сайта.

CMS получает из него все абсолютные URL:

- canonical;
- Open Graph;
- sitemap;
- robots;
- JSON-LD;
- RSS;
- абсолютные ссылки на страницы и ресурсы, если они нужны.

В шаблонах нельзя вручную дублировать домен. Использовать функции:

```jinja
{{ url_for("article-city-history") }}
{{ asset_url("images/logo.svg") }}
{{ canonical_url(page) }}
```

CMS должна корректно поддерживать как root deployment:

```yaml
base_url: "https://example.com"
```

так и GitHub Pages project path:

```yaml
base_url: "https://username.github.io/repository"
```

Все внутренние ссылки и ресурсы должны учитывать path prefix. Не предполагать, что сайт всегда размещён в корне домена.

При смене домена достаточно изменить `site.base_url` и выполнить внешнюю настройку DNS и Custom domain в GitHub Pages. Агент не выполняет DNS-настройку и не изменяет настройки аккаунта GitHub; он может подготовить необходимые файлы и короткую инструкцию владельцу сайта.

---

# 6. Модель контента и Front Matter

Все страницы имеют общую модель `Page`, независимо от исходного формата.

Основные поля:

| Поле | Тип | Назначение |
|---|---|---|
| `id` | string | Стабильный идентификатор материала |
| `title` | string | Заголовок |
| `description` | string, optional | Описание для SEO и превью |
| `layout` | string, optional | Имя layout |
| `route` | string, optional | Переопределение URL |
| `status` | enum | `draft` или `published` |
| `visibility` | enum | `public`, `unlisted`, `hidden` |
| `publish_at` | datetime, optional | Начало публикации |
| `unpublish_at` | datetime, optional | Конец публикации |
| `date` | date/datetime, optional | Дата материала, не равна времени публикации |
| `updated` | date/datetime, optional | Дата обновления |
| `image` | string, optional | Путь к основному изображению относительно `paths.assets` |
| `image_alt` | string, optional | Текст альтернативы для основного изображения в layout |
| `image_profile` | string, optional | Имя профиля для проверки основного и SEO-изображений |
| `tags` | list[string] | Теги |
| `seo` | object, optional | Явные SEO-переопределения |
| `metadata` | object, optional | Дополнительные поля материала, доступные в шаблоне через `page.metadata` |

Правила:

1. `id` должен быть уникальным. Для материалов, на которые ссылаются другие материалы или коллекции, ID должен быть явным.
2. Если `id` отсутствует у обычной страницы, допустимо получить эффективный ID из относительного пути. Такой ID может измениться при переносе/переименовании файла; CMS должна явно предупреждать об этом, если на него есть ссылки.
3. `route` по умолчанию строится из относительного пути под `content/`. Явный `route` переопределяет вычисленный маршрут.
4. Все маршруты нормализуются и проверяются на конфликты. Перед записью builder проверяет также конечные пути страниц, ресурсов, файлов из `static/` и SEO-артефактов. Например, при включённом sitemap файл `static/sitemap.xml` конфликтует с генерируемым `sitemap.xml`. Диагностика указывает общий выходной путь и оба источника.
5. `publish_at` и `unpublish_at` должны содержать timezone либо быть нормализованы по строго заданному правилу. Не интерпретировать наивные datetime молча.
6. `publish_at < unpublish_at`, если оба заданы.
7. `date` не управляет публикацией; для этого предназначены `publish_at` и `unpublish_at`.
8. Неизвестные поля Front Matter проверяются схемой. Произвольные поля разрешаются только в явно объявленном дополнительном объекте metadata.

## 6.1. Статус и видимость

`status`:

- `draft` — не публиковать;
- `published` — материал допущен к публикации с учётом дат.

`visibility`:

- `public` — публиковать, включать в навигацию/поиск/sitemap согласно настройкам;
- `unlisted` — генерировать страницу, но исключать из навигации, внутренних поисковых индексов, RSS и sitemap; добавлять `noindex`;
- `hidden` — не генерировать страницу в production.

Правила времени при сборке на момент `as_of`:

```python
publishable = (
    page.status == "published"
    and page.visibility != "hidden"
    and (page.publish_at is None or as_of >= page.publish_at)
    and (page.unpublish_at is None or as_of < page.unpublish_at)
)
```

Для `unlisted` страница генерируется, но не попадает в публичные перечни и sitemap. Это не средство защиты: любой, кто знает URL, может открыть такую страницу.

Коллекции страниц, доступные шаблонам в production, по умолчанию содержат только `public`-страницы, прошедшие проверку `publishable` при том же `as_of`. Это правило распространяется и на списки внутри HTML, например на `collections.places` в § 3.2.

После `unpublish_at` страница исключается из следующей сборки. GitHub Pages не предоставляет серверной проверки срока действия страницы; до следующего успешного deployment ранее опубликованный файл может оставаться доступен.

---

# 7. Композиция страниц и дизайн

AFCMS поддерживает три уровня композиции.

## 7.1. Global layout

Общий каркас сайта:

- HTML document;
- head и SEO metadata;
- header/navigation;
- main container;
- footer;
- глобальные CSS/JS;
- общая типографика и design tokens.

## 7.2. Reusable components

Самостоятельные визуальные и функциональные модули: галерея, карта, видео, карточка, сетка, карусель, интерактивная шкала и т. п.

## 7.3. Page-specific design

Агент может создавать:

- уникальный layout;
- отдельный `.html.j2`;
- собственные CSS/JS;
- уникальную композицию компонентов;
- страницу с полностью самостоятельной DOM-структурой.

Свобода дизайна не ограничивается существующими компонентами. Существующие компоненты следует переиспользовать, когда их семантика подходит; нельзя насильно объединять несвязанные решения только ради уменьшения количества файлов.

---

# 8. Контракт компонента

Рекомендуемая структура:

```text
components/
  gallery/
    component.yml
    schema.json
    template.html.j2
    styles.css
    script.js
    examples/
      basic.md
    tests/
```

Пример `component.yml`:

```yaml
api_version: 1
name: gallery
description: Responsive image gallery.
entrypoint: template.html.j2
schema: schema.json
assets:
  css:
    - styles.css
  js:
    - script.js
dependencies: []
```

`schema.json` описывает публичные параметры компонента. Неизвестные параметры по умолчанию запрещены через `additionalProperties: false`.

Компонент обязан:

1. иметь уникальное имя;
2. иметь валидную схему параметров;
3. иметь HTML/Jinja entrypoint;
4. явно объявлять CSS/JS;
5. объявлять зависимости от других компонентов;
6. не ссылаться на файлы за пределами разрешённых директорий;
7. иметь пример использования;
8. иметь тест минимального валидного сценария.

## 8.1. Контракт JavaScript

JavaScript компонента использует ES Modules и единый API:

```javascript
export function mount(root, props) {
    // Initialize component.

    return () => {
        // Optional cleanup.
    };
}
```

- `root` — корневой DOM-элемент конкретного экземпляра;
- `props` — данные конкретного экземпляра;
- возвращаемая функция — необязательная очистка.

На странице может находиться несколько экземпляров одного компонента. Инициализация должна работать для каждого экземпляра независимо.

HTML компонента должен содержать устойчивый маркер, например `data-afcms-component="gallery"`. Props должны сериализоваться безопасным и однозначным способом, например в отдельный JSON script node или атрибут/узел данных с корректным escaping.

## 8.2. CSS

- Стили компонентов должны иметь namespace, например `.c-gallery`.
- Глобальные стили принадлежат `assets/css/` или design tokens.
- Не использовать глобальные селекторы компонентов без явного основания.
- Не подключать один stylesheet несколько раз.
- CSS компонента подключается только при наличии компонента на странице.

## 8.3. Asset dependency graph

Если `article-carousel` зависит от `article-card`, CMS должна включить CSS/JS обеих сущностей ровно один раз.

Нужно проверять:

- отсутствующие зависимости;
- циклические зависимости;
- повторные asset paths;
- конфликты имён;
- обращения за пределы корня проекта.

В первой версии разрешены локальные статические ES Modules. Обязательный Node/npm bundling pipeline не вводить без реального требования. Подключение сторонних библиотек должно быть явным, предпочтительно через локально хранимые и зафиксированные ресурсы.

---

# 9. Python Core: модули и контракты

Пакет называется `afcms`, CLI — `afcms`.

## 9.1. Предлагаемая структура пакета

```text
src/
  afcms/
    config/
    discovery/
    content/
    references/
    templating/
    markdown/
    components/
    assets/
    urls/
    scheduling/
    build/
    seo/
    validation/
    indexing/
    harness/
    cli/
```

Не создавать пустые пакеты для всех каталогов заранее. Папка и модуль появляются вместе с первой реальной функциональностью.

## 9.2. Границы ответственности

| Модуль | Ответственность | Основной результат |
|---|---|---|
| `config` | Загрузка и валидация `site.yml` | `SiteConfig` |
| `discovery` | Поиск исходников и ресурсов | `ProjectRegistry` |
| `content` | Front Matter, Page/Collection models | `Page`, `Collection` |
| `references` | Связи по ID и URL | `ReferenceGraph` |
| `templating` | Jinja environments и loaders | Rendered template text |
| `markdown` | Markdown parsing | HTML body |
| `components` | Registry, schema validation, rendering | Component output + dependencies |
| `assets` | CSS/JS/images/fonts collection | `AssetManifest` |
| `urls` | Маршруты и base URL | URL resolver |
| `scheduling` | Правила публикации | Visibility decision |
| `build` | Оркестрация полной сборки | `BuildResult` |
| `seo` | Sitemap, robots, feeds, metadata | SEO artifacts |
| `validation` | Source/output checks | Diagnostics |
| `indexing` | Индекс сайта для агентов | `.cms/index.json` |
| `harness` | Контекст и инструкции агента | Context pack |
| `cli` | Интерфейс запуска функций | Text/JSON result |

## 9.3. Общие модели

Использовать типизированные Pydantic-модели. Концептуально:

```python
class Page:
    id: str
    source_path: Path
    format: PageFormat
    title: str
    description: str | None
    route: str
    layout: str | None
    status: PageStatus
    visibility: VisibilityMode
    publish_at: datetime | None
    unpublish_at: datetime | None
    content: str
    metadata: dict[str, object]
```

```python
class RenderContext:
    site: SiteConfig
    page: Page
    collections: CollectionRegistry
    components: ComponentRegistry
    assets: AssetCollector
    as_of: datetime
```

```python
class RenderedPage:
    page_id: str
    html: str
    dependencies: set[str]
    assets: AssetManifest
```

```python
class Diagnostic:
    code: str
    severity: str
    file: str | None
    line: int | None
    message: str
    hint: str | None
```

```python
class BuildResult:
    output_dir: Path
    pages_built: int
    assets_written: int
    diagnostics: list[Diagnostic]
    manifest_path: Path
```

Это концептуальные контракты. При реализации допускается уточнять поля, но не смешивать обязанности модулей.

## 9.4. Правила зависимостей модулей

- `content` не зависит от `build`.
- `templating` не управляет discovery и не читает произвольные файлы сайта.
- `components` не управляет deployment.
- `seo` получает нормализованные модели и URL resolver, но не парсит исходные Markdown самостоятельно.
- `validation` использует общие модели и build output, но не дублирует парсеры.
- `cli` только преобразует аргументы в вызовы публичных сервисов и форматирует результаты.
- `build` оркестрирует модули, но не содержит специфическую логику компонентов или предметного контента.

---

# 10. Pipeline сборки

Предлагаемый порядок полной сборки:

```text
1. Load and validate site.yml
2. Validate UTF-8 source files
3. Discover content, layouts, components and assets
4. Parse Front Matter and build typed models
5. Validate IDs, routes and references
6. Resolve publication state using explicit as_of
7. Build component/template/asset dependency graph
8. Render .md and .md.j2 pages
9. Render .html.j2 pages
10. Apply layouts where appropriate
11. Collect and fingerprint assets
12. Generate SEO artifacts
13. Validate generated HTML and internal links
14. Write build manifest
15. Atomically publish output directory
```

Порядок отдельных стадий может уточняться, если это требуется для корректного разрешения ссылок и шаблонов. Зависимости и циклы должны быть определены явно.

## 10.1. Build graph

Граф должен отражать зависимости:

```text
content/page.md
      |
      v
layout/article.html.j2
      |
      v
layout/base.html.j2
      |
      +------> partials/header.html.j2
      +------> partials/footer.html.j2
      +------> design tokens
      +------> component assets
```

В MVP граф нужен для диагностики, отслеживания зависимостей и корректного сбора assets. Инкрементальную сборку реализовать позже, после полной детерминированной сборки.

## 10.2. Ошибки

Любая ошибка должна указывать на исходник, а не только на сгенерированный HTML.

Пример:

```text
ERROR E204
Source: content/articles/history.md
Field: image
Value: /images/history.webp
Reason: Image not found.
Hint: Check the path relative to the site asset root.
```

Traceback показывается только в debug mode. Обычный вывод предназначен для быстрого исправления агентом.

---

# 11. Детерминированность и воспроизводимость

Build принимает явный параметр `as_of`:

```bash
afcms build --as-of 2026-12-01T05:00:00Z
```

Внутри сборки запрещено самостоятельно запрашивать текущее время для принятия решений о содержимом. Время передаётся через общий контекст.

Одинаковые:

- Git commit;
- версия AFCMS;
- версии зависимостей;
- конфигурация;
- `as_of`;

должны давать одинаковые файлы output.

Требования:

- сортировать обход файлов и коллекций;
- сериализовать JSON со стабильным порядком ключей;
- не включать случайные ID и текущее время в HTML;
- не использовать mtime файлов как содержательные данные сборки;
- fingerprints вычислять по содержимому;
- нормализовать относительные пути;
- записывать output атомарно через временный каталог;
- build manifest не должен вносить недетерминированные значения.

Для проверки дважды собрать один и тот же проект с одинаковым `as_of` и сравнить SHA-256 всех выходных файлов.

---

# 12. UTF-8 policy

**Все текстовые файлы AFCMS и сайтов обязаны использовать UTF-8.**

Обязательные правила:

- UTF-8 only;
- UTF-8 BOM запрещён;
- LF line endings предпочтительны и проверяются;
- запрещено угадывать кодировку;
- запрещён fallback на Windows-1251 и другие legacy encodings;
- чтение текстовых файлов выполняется со strict decoding;
- запись текстовых файлов всегда явно задаёт `encoding="utf-8"`;
- бинарные файлы не декодируются как текст.

Это относится к Markdown, YAML, JSON, HTML/Jinja, CSS, JS, Python, TOML, XML, SVG и документации.

Обязательный блок в корневом `AGENTS.md` каждого сайта:

```markdown
## Encoding policy

- All text files MUST use UTF-8.
- UTF-8 BOM is forbidden.
- Use LF line endings.
- Never guess or auto-detect encoding.
- Never use Windows-1251 or other legacy encodings.
- All generated text files MUST be UTF-8.
```

`afcms check` должен обнаруживать невалидный UTF-8 и BOM. Нарушение LF даёт E102. Настройка `quality.source_excludes` принимает относительные пути к файлам и деревьям для исключения из общего обхода независимо от Git. Загружаемые конфигурации, контент, шаблоны и текстовые ресурсы по-прежнему проходят проверку при чтении.

---

# 13. Assets и изображения

## 13.1. Image profiles

Размеры изображений задаются профилями конкретного сайта, а не универсальными жёсткими константами Core.

Пример:

```yaml
profiles:
  og:
    width: 1200
    height: 630
    formats: [webp, png, jpg]
    max_size: 300kb

  article-cover:
    min_width: 1200
    aspect_ratio: 1.777
    formats: [webp, avif, jpg]

  gallery:
    min_width: 1000
    formats: [webp, avif, jpg]

  thumbnail:
    min_width: 400
    aspect_ratio: 1.5
```

Это пример начальных настроек; реальные профили подбираются под дизайн сайта.

## 13.2. Image Auditor

Проверяет:

- существование файла;
- декодируемость изображения;
- формат;
- ширину и высоту;
- aspect ratio;
- размер файла;
- соответствие профилю;
- наличие alt;
- дублирующиеся изображения;
- неиспользуемые изображения.

По возможности AFCMS должна уметь генерировать responsive variants и `srcset`, но эта возможность не должна задерживать MVP.

## 13.3. Asset paths

Все пути к локальным ресурсам должны проходить через единый resolver. В шаблонах и компонентах не конструировать абсолютные URL вручную.

---

# 14. SEO и Quality Engine

По возможности проверки должны быть детерминированными и выполняться скриптами. Если детерминированную проверку сложно или невозможно реализовать, агент проверяет результат самостоятельно и описывает, что проверил и что обнаружил. Например, скрипт проверяет наличие alt, а агент оценивает, передаёт ли текст смысл изображения. Сетевые проверки запускаются отдельно от локальных.

## 14.1. Offline checks

| Проверка | Уровень по умолчанию |
|---|---|
| UTF-8/BOM | Error |
| YAML/config syntax | Error |
| Front Matter schema | Error |
| Duplicate IDs | Error |
| Duplicate routes | Error |
| Jinja syntax/undefined values | Error |
| Component schema | Error |
| Missing component dependencies | Error |
| Broken internal links | Error |
| Missing local assets | Error |
| Broken local anchors | Error |
| Invalid generated HTML | Error или Warning по правилу |
| Missing title | Error |
| Missing description | Warning или Error по типу страницы |
| Missing image alt | Error для содержательных изображений |
| Orphan pages | Warning |
| Unused assets/components | Warning |
| Large images | Warning или Error по профилю |
| Duplicate SEO metadata | Warning |

Уровни должны быть конфигурируемыми, но критические ошибки нельзя молча игнорировать.

## 14.2. Online checks

Запускаются отдельно:

```bash
afcms check --online --online-timeout 15
```

Примеры:

- доступность внешних ссылок;
- доступность внешних изображений;
- доступность production URL;
- проверка внешних ресурсов.

Нестабильность внешнего сервера не должна ломать обычную локальную сборку и offline CI. По умолчанию тайм-аут операции сокета составляет 5 секунд. `--online-timeout` позволяет задать положительное значение в секундах при включённом `--online`. Значение применяется к каждой операции, в том числе при повторе и переходе HEAD → GET после ответа 405 или 501. Сетевые результаты содержат применённый `timeout_seconds`, метод, адрес назначения, редиректы, HTTP-статус, причину ошибки, полную длительность, число попыток и исходный файл. Тайм-аут также указан в текстовой диагностике `W710`. `afcms doctor` сообщает доступность настроек SSL локально. [Контракт CLI](../src/afcms/presets/common/AFCMS-CLI.md)

## 14.3. SEO artifacts

По настройкам сайта генерируются:

- `sitemap.xml`;
- `robots.txt`;
- RSS/Atom feed;
- `404.html`;
- canonical metadata;
- Open Graph metadata;
- Twitter/X metadata;
- JSON-LD.

SEO metadata формируется из Page и SiteConfig. Front Matter может переопределить значения через типизированный объект `seo`, но домен не дублируется в материалах.

`unlisted` исключается из sitemap/feed/navigation/internal search и получает `noindex`. `hidden` и недоступные по времени страницы не попадают в output.

---

# 15. Agent Harness и экономия токенов

Harness — одна из центральных частей AFCMS, а не набор необязательных подсказок.

## 15.1. Модель progressive disclosure

Агент получает знания в четыре шага:

1. **Root instructions** — короткий `AGENTS.md` с основными правилами.
2. **Навигация по проекту** — граф исходников в `codebase-memory` и предметный индекс сайта (§ 15.4).
3. **Task skill** — инструкция только по текущему типу задачи.
4. **Local contract** — схема, пример и файлы конкретного компонента/страницы.

Агент не должен читать весь Core, все Skills и всю документацию для изменения одной статьи.

Для работы с кодом можно использовать `codebase-memory`, например чтобы найти вызовы компонента перед изменением API. Для запроса выбирай индекс репозитория конкретного сайта. Для базовых задач достаточно CLI и файлов сайта.

ID, маршруты и примеры ищи через `afcms context` или `afcms inspect`. При использовании графа сверяй найденные связи с текущими файлами сайта.

Сборка, локальные проверки и публикация сайта работают независимо от `codebase-memory`.

## 15.2. `AGENTS.md`

Корневой файл сайта должен быть коротким. В нём только:

- что это за проект;
- где находится `site.yml`;
- основные пути;
- запреты и правила;
- требование UTF-8;
- рабочий цикл, описание дополнительного инструмента `codebase-memory` и порядок проверок из § 14;
- указание, как получить релевантный context pack.

Цель — ориентировочно 500–800 токенов, но это бюджет, а не повод удалять критические правила.

## 15.3. Skills

Рекомендуемый набор:

```text
.agents/
  skills/
    cms-overview/
      SKILL.md
    content-authoring/
      SKILL.md
    content-modeling/
      SKILL.md
    page-design/
      SKILL.md
    component-development/
      SKILL.md
    design-system/
      SKILL.md
    seo/
      SKILL.md
    image-optimization/
      SKILL.md
    quality-assurance/
      SKILL.md
    publishing/
      SKILL.md
```

Skills должны быть небольшими и предметными. Например, `content-authoring` не должен содержать руководство по CSS или устройству JavaScript runtime.

Общий skill `cms-overview` направляет агента к CLI и сценариям в `AFCMS-CLI.md`. Wheel содержит комплект skills, а `init-site` копирует их в `.agents/skills/` нового сайта. В `afcms context` действует инструкция проекта, при её отсутствии используется комплектная версия из установленного пакета.

## 15.4. Project index

`.cms/index.json` генерируется AFCMS. Он должен содержать компактную карту:

- имя сайта и base URL;
- типы и пути контента;
- page IDs и routes;
- доступные layouts;
- компоненты и их краткие описания;
- пути к схемам и примерам;
- связи и зависимости;
- команды проверок;
- версию формата индекса.

Индекс не должен копировать полный текст всех материалов. Для поиска по материалам предусмотреть отдельную команду и выдачу результатов по запросу.

## 15.5. Context packs

Примеры:

```bash
afcms context --list-tasks
afcms context --task content
afcms context --task content --target article-city-history
afcms context --task component:gallery
afcms context --task page-design --target page-interactive-map
```

Context pack должен выдавать только необходимое:

- правила соответствующего типа задачи;
- относящиеся к задаче пути;
- нужные схемы;
- связанные компоненты/layouts;
- примеры;
- команды проверки.

Не включать в ответ содержимое всех страниц сайта без явного запроса.

## 15.6. Бюджет контекста

Добавить проверку размеров:

- `AGENTS.md`;
- Skills;
- стандартного context pack;
- project index.

Контекст ограничен 12 000 байтами UTF-8. В поле `omitted` перечисляются опущенные данные и способы их запросить. Проверка индекса и инструкций сообщает о превышении их бюджетов.

## 15.7. CLI

CLI — внутренний интерфейс агента, не пользовательская админка. Все команды должны иметь текстовый и машинно-читаемый режим. Для JSON output нужны стабильная схема, стабильные exit codes и отсутствие случайного дополнительного текста в stdout.

Предлагаемый набор:

| Команда | Назначение |
|---|---|
| `afcms init-site` | Создать рекомендуемую структуру сайта |
| `afcms context` | Выдать task-specific context pack |
| `afcms index` | Перестроить индекс проекта |
| `afcms list` | Список страниц, компонентов, ресурсов, шаблонов и коллекций |
| `afcms inspect` | Контракт сущности, состав коллекции или навигации на срезе |
| `afcms search` | Поиск по содержимому и метаданным |
| `afcms validate` | Проверка исходников |
| `afcms check` | Полный offline QA |
| `afcms build` | Генерация сайта |
| `afcms preview` | Локальный preview server для проверки человеком/Playwright |
| `afcms report` | Новый расчёт проверочной сборки в памяти |
| `afcms doctor` | Локальные сведения об установке и настройках SSL |
| `afcms scheduling` | Состояние и ближайшие публикации |

Не реализовывать все команды заранее. Каждая команда добавляется вместе с реальным сценарием использования.

Команды должны принимать `--format json` там, где это полезно.

---

# 16. Генератор структуры сайта

Обязательная команда:

```bash
afcms init-site --preset editorial
```

Дополнительный минимальный preset:

```bash
afcms init-site --preset minimal
```

Команда неинтерактивна и поддерживает параметры, например:

```bash
afcms init-site \
  --preset editorial \
  --name "Example Website" \
  --base-url "https://example.com" \
  --language ru \
  --timezone Europe/Moscow
```

## 16.1. Preset `editorial`

Создаёт рекомендуемый сайт для наполнения:

```text
content/
  pages/
    home.md
    about.md
    contacts.md
  articles/
    example-article.md
  snippets/

data/
  navigation.yml
  categories.yml
  collections/

design/
  layouts/
  partials/
  macros/
  tokens/

components/
  hero/
  callout/
  article-card/
  article-grid/
  gallery/
  video/

assets/
  css/
  js/
  images/
  fonts/

static/
  files/

schemas/
  content/

tests/
  integration/

.agents/
  skills/

.github/
  workflows/

.cms/
```

Примеры должны быть валидными и явно обозначенными как starter content. Их можно заменить или удалить без нарушения Core.

## 16.2. Preset `minimal`

Создаёт только обязательные директории, конфигурацию, минимальный layout, пример страницы, базовые Skills, проверки и workflow.

## 16.3. Безопасность генератора

- Не перезаписывать существующие пользовательские файлы молча.
- Повторный запуск должен сообщать о конфликтах.
- Поддержать dry-run.
- Создавать файлы в UTF-8/LF.
- Генерировать стабильную структуру.
- Версионировать шаблоны preset.
- Тестировать оба preset через golden/integration tests.

---

# 17. Публикации по расписанию и GitHub Pages

GitHub Pages — статический хостинг. Он не запускает код в момент `publish_at` и не удаляет страницу самостоятельно по `unpublish_at`.

Поэтому AFCMS использует scheduled build workflow.

## 17.1. Workflow

```text
GitHub push / merge to main
          |
          v
   Validate + Build
          |
          v
      Deploy Pages

GitHub scheduled trigger
          |
          v
  Read latest main commit
          |
          v
  Build with current UTC time
          |
          v
  Compare generated result
          |
          v
  Deploy if publication state changed
```

Рекомендуется раздельно иметь:

- `validate.yml` — Pull Request checks;
- `deploy.yml` — deployment после merge/push в production branch;
- `scheduler.yml` — повторная проверка scheduled publishing.

Планировщик запускает сборку с текущим UTC временем. Интервал и фактическая точность зависят от GitHub Actions; scheduled workflow может задерживаться. Нельзя обещать публикацию строго в секунду.

Следующий запуск должен сверять актуальное состояние с текущим временем, поэтому пропущенный запуск не должен навсегда ломать расписание.

## 17.2. Домен

AFCMS генерирует корректные URL по `site.base_url`. Пользователь самостоятельно:

- настраивает DNS;
- добавляет/подтверждает Custom domain в GitHub Pages;
- при необходимости настраивает домен и HTTPS в настройках GitHub.

AFCMS может сформировать подсказку или подготовить файл `CNAME`, если это требуется выбранным способом deployment, но не заявляет, что файл заменяет настройку Custom domain в GitHub.

---

# 18. Тестирование

Минимальный набор обязательных тестов Core:

1. YAML и Front Matter parsing.
2. Все три формата страниц.
3. Jinja `extends`, `include`, `import`, macros.
4. StrictUndefined diagnostics.
5. Markdown escaping и component placeholders.
6. Component schema validation.
7. Component dependency graph и cycle detection.
8. Asset collection и дедупликация.
9. URL resolution с корнем домена и project path prefix.
10. Duplicate IDs/routes.
11. Внутренние ссылки и anchors.
12. Scheduling boundary cases.
13. UTF-8/BOM/LF validation.
14. SEO output.
15. Детерминированность повторной сборки.
16. Безопасная запись output и отсутствие устаревших файлов.
17. Presets `minimal` и `editorial`.
18. Конфликт между файлом из `static/` и генерируемым артефактом. Сборка завершается с диагностикой, предыдущий успешный output сохраняется.

## 18.1. Browser tests

Для демонстрационного сайта предусмотреть Playwright:

- страница открывается;
- нет runtime JS errors;
- локальные assets загружаются;
- интерактивные компоненты инициализируются;
- несколько экземпляров одного компонента работают независимо;
- responsive layout проверяется на нескольких viewport;
- базовые accessibility assertions.

Визуальные тесты демо сравнивают PNG-эталоны главной страницы, статьи и списка мест с галереей при ширине 390 и 1280 пикселей. Эталоны создаются и проверяются в Chromium на Ubuntu 24.04 с фиксированным `as_of`. Отдельные smoke tests проверяют поведение компонентов.

---

# 19. Структура репозитория CMS Core

Отдельный репозиторий:

```text
afcms/
  pyproject.toml
  uv.lock
  README.md
  AGENTS.md

  src/
    afcms/
      config/
      discovery/
      content/
      references/
      templating/
      markdown/
      components/
      assets/
      urls/
      scheduling/
      build/
      seo/
      validation/
      indexing/
      harness/
      cli/

  presets/
    minimal/
    editorial/

  docs/
    architecture/
    contracts/

  tests/
    unit/
    integration/
    fixtures/
    golden/

  .github/
    workflows/
```

Core публикуется как отдельный Python package. Сайты закрепляют конкретную версию AFCMS и полный набор зависимостей в lock-файле.

Не использовать Git submodule как основной способ распространения Core. Отдельный package проще обновлять и версионировать независимо от сайтов.

Пример `pyproject.toml` (версии зависимостей должны быть зафиксированы при реальной реализации):

```toml
[project]
name = "afcms"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "Jinja2",
    "markdown-it-py",
    "pydantic>=2",
    "PyYAML",
    "Pillow",
]

[project.scripts]
afcms = "afcms.cli:main"
```

Дополнительные инструменты вроде pytest, Playwright, HTML validator, CSS/JS linters и image tooling должны быть разделены на optional development/test dependencies, если они не нужны в runtime Core.

---

# 20. Этапы реализации

Этапы 0–2 вместе дают первый сквозной результат из § 24. Каждый этап должен оставлять проект в рабочем состоянии.

## Этап 0. Изучение репозитория и технический каркас

Задачи:

- изучить текущую среду и репозиторий;
- создать/проверить `pyproject.toml`;
- определить минимальную поддерживаемую версию Python;
- настроить форматирование, lint и тесты;
- зафиксировать зависимости;
- создать пакет `afcms` и CLI entry point;
- добавить ADR для решений, которые потребуют уточнения.

Готово, когда:

- пакет устанавливается;
- CLI запускается;
- тесты запускаются;
- lock-файл воспроизводим;
- CI Core проходит.

## Этап 1. Config, discovery и content models

Задачи:

- Pydantic schema для `site.yml`;
- строгая UTF-8 проверка;
- discovery исходников;
- определение трёх форматов;
- Front Matter parser;
- Page/PageFormat/Status/Visibility models;
- контракт коллекции страниц на одном примере из `data/collections/`. Для `collections.places` из § 3.2 определить, какие материалы попадают в коллекцию и в каком порядке их получит шаблон;
- route и ID validation.

Готово, когда AFCMS может прочитать demo project, построить typed registry и выдать точные ошибки на некорректные материалы.

## Этап 2. Минимальный rendering pipeline

Первым реализуется сквозной тест из § 24. Команда `afcms build --as-of 2026-12-01T05:00:00Z` читает одну `.md`-страницу, применяет layout и записывает HTML в настроенный выходной каталог. Тест сравнивает относительные пути и байты файлов двух чистых сборок с одинаковыми входами. Затем добавляется поддержка `.md.j2` и `.html.j2`.

Задачи:

- Markdown rendering;
- два Jinja environments;
- Jinja loader;
- layouts, inheritance, includes, macros;
- `.md` и `.md.j2`;
- `.html.j2`;
- обработка `content` в layout;
- диагностика template errors с путём исходника.

Готово, когда все три вида страниц генерируют корректный HTML на тестовом сайте.

## Этап 3. Components и asset manager

Задачи:

- component registry;
- `component.yml` parser;
- JSON Schema validation;
- component rendering;
- component dependency graph;
- CSS/JS collection;
- ES Modules mount contract;
- дедупликация и проверка assets.

Готово, когда одна страница использует несколько компонентов, несколько экземпляров одного компонента и зависимости без повторного подключения файлов.

## Этап 4. Static builder и URL resolver

Задачи:

- маршрутизация страниц;
- base URL и GitHub Pages path prefix;
- внутренние ссылки;
- references;
- output writer;
- deterministic build manifest;
- atomic build output.

Готово, когда demo site полностью генерируется в отдельный output directory и две сборки дают идентичные файлы.

## Этап 5. Content lifecycle и scheduling

Задачи:

- draft/published;
- public/unlisted/hidden;
- `publish_at` / `unpublish_at`;
- единый `as_of`;
- тесты граничных значений;
- список ближайших событий.

Готово, когда одинаковая сборка на заданный `as_of` даёт правильный состав опубликованных страниц.

## Этап 6. SEO и Quality Engine

Задачи:

- sitemap/robots/RSS/404;
- canonical/Open Graph/JSON-LD;
- внутренние links и anchors;
- image auditor и profiles;
- HTML output validation;
- offline/online check separation;
- стабильные diagnostic codes.

Готово, когда `afcms check` выявляет ошибки тестового сайта и указывает на исходные файлы.

## Этап 7. Agent Harness и init-site

Задачи:

- короткий корневой `AGENTS.md` в обоих presets с правилами навигации и проверки результата (§ 14 и § 15.1);
- Skills;
- machine-readable index;
- `afcms context --task`;
- inspect/search/list;
- JSON output contracts;
- генератор preset `minimal` и `editorial`;
- контекстные бюджеты.

Готово, когда на новом сайте агент выполняет сценарии B и C без чтения исходников Core. Тест генератора проверяет работу CLI без подключения к `codebase-memory`. В `AGENTS.md` обоих presets инструмент описан как дополнительный для работы с кодом.

## Этап 8. GitHub Actions и production demo

Задачи:

- PR validation workflow;
- deployment workflow;
- scheduled publishing workflow;
- Pages artifact;
- demo site с несколькими типами страниц;
- Playwright smoke tests;
- публикация проверенного wheel AFCMS в GitHub Releases по тегу версии;
- документация пользовательской настройки DNS/Custom domain.

Готово, когда тестовый сайт публикуется на GitHub Pages без backend и scheduled build корректно меняет состав output при наступлении даты публикации/снятия.

## Контракты первой реализации

- Схемы конфигурации, Front Matter и описания компонентов доступны через `afcms schema site`, `afcms schema front_matter` и `afcms schema component`. Генератор сохраняет эти схемы в `schemas/` сайта. Неизвестные поля этих объектов запрещены. Публикационные даты и CLI `--as-of` принимают ISO 8601 со смещением UTC. При отсутствии аргумента CLI один раз определяет текущее время UTC и передаёт его в Core.
- ID состоят из групп строчных букв ASCII и цифр, разделённых дефисами. Вычисляемый ID строится из имени и каталогов исходника. Маршрут строится из тех же каталогов и имени, кроме конечного `index`. Сегменты маршрута состоят из букв ASCII, цифр, дефисов и подчёркиваний. Core нормализует регистр. При `build.trailing_slash: true` маршрут `/about/` ведёт в `about/index.html`. При `false` маршрут `/about` публикуется по URL `/about.html`. Главная страница использует `index.html` в обоих режимах.
- `data/collections/places.yml` задаёт `paths` относительно `paths.content`, явные `ids` или оба поля. В выборку попадает объединение совпадений. `order` принимает `id`, `title` или `date_desc`. При равенстве ключей применяется ID. В шаблоне список доступен через `collections.places`. Файлы YAML и JSON непосредственно в `data/` доступны через `data`. Меню поддерживает плоские пункты с явным `id` страницы, внешние HTTP(S)-ссылки, группы и вложенные `children`. Шаблонная переменная `navigation` содержит разрешённые пункты и дочерние ветки в исходном порядке. CLI открывает схемы `collection` и `navigation` и показывает фактический состав одноимённых сущностей на срезе.
- В Markdown ссылки с начальным `/` учитывают префикс `base_url`. Для ссылок между шаблонами доступны `url_for(id, absolute=False, anchor=None)`, `canonical_url(page)` и `asset_url(path, absolute=False)`. HTML-страница выбирает layout через Jinja `extends` или формирует документ самостоятельно. Документ содержит явный закрывающий тег `head` для метаданных и ресурсов. Вставка содержимого Markdown проходит через `content` в layout. Для включения сырого HTML в Markdown используется `build.markdown_html: true`.
- Входной шаблон компонента получает объект `props`. Core создаёт корень с атрибутами `data-afcms-component` и `data-afcms-props`. В `.md.j2` вставка занимает отдельный блок. JSON Schema параметров использует Draft 2020-12, корневой тип `object` и `additionalProperties: false`. CSS и JS подключаются в порядке зависимостей. Для ресурсов, загружаемых CSS или ES Modules относительно объявленного файла, предусмотрен список `assets.files`. При fingerprinting Core помещает дерево ресурсов под префикс хеша с сохранением относительных путей.
- Профили изображений хранятся в `data/image-profiles.yml`. Для изображений в HTML профиль можно задать атрибутом `data-afcms-image-profile`, для изображения материала полем `image_profile`. Порог `max_size` принимает целое количество байт либо значение с суффиксом `b`, `kb` или `mb`. Допуск пропорций составляет 1%. Уровень предупреждения настраивается в `quality.levels` по коду `W…` со значением `warning`, `error` или `off`. `seo.error_page` управляет генерацией `404.html`.
- CLI с `--format json` возвращает объект с `ok` и полями результата. При ошибке возвращаются `ok: false` и массив `diagnostics`. Коды завершения `0`, `1` и `2` означают успех, ошибку проекта и ошибку аргументов соответственно. `validate` проверяет контракты и синтаксис, `check` выполняет проверку с рендерингом в памяти, `build` публикует локальный результат. `report` заново выполняет расчёт в памяти. Ответы различают `operation`, `output_written`, `assets_processed` и `as_of`, а `output_dir` и `manifest_path` относятся к записанным артефактам `build`. `check --online` дополнительно проверяет внешние HTTP(S) URL.
- Манифест `_afcms/manifest.json` содержит SHA-256 артефактов и граф шаблонов, компонентов и ссылок по ID. Каталог существующей сборки с манифестом заменяется атомарно на Linux и macOS на файловых системах, поддерживающих обмен каталогов. GitHub Actions и локальная установка используют сценарий `scripts/install_afcms.py`, закреплённые версию Core и зависимости из `requirements.lock`. Источник Core задаётся в `afcms-install.json` как индекс pip, HTTP(S) URL или проверенный локальный wheel в `vendor/`. Сравнение манифестов в планировщике исключает повторную публикацию идентичных файлов.

---

## Поставка 0.3.0

Этапы 2, 6 и 7 охватывают Markdown-изображения `asset:`, проверку разметки, SEO, доступности и комплектный preset `accessible`. Этап 8 проверяет публикацию из wheel. `quality.site_preferences` включает проверку панели и уведомления для каждого материала. Отсутствие настройки сохраняет совместимость существующих layouts. `quality.legacy_markup` включает проверку импорта. Результаты сборки содержат `image_measurements`. Новые поля `seo.author`, `seo.images`, `min_area` и `aspect_ratios` описаны в справке. [Контракты, примеры и переход с предыдущей версии](../src/afcms/presets/common/AFCMS-CLI.md)

# 21. Сквозные acceptance tests

## Сценарий A. Человек добавляет новость вручную

1. Копирует пример `.md` в `content/articles/`.
2. Меняет заголовок, описание, дату, текст и изображение.
3. Не пишет HTML/CSS/JS.
4. CI проверяет ID, URL, изображение, Front Matter и ссылки.
5. После merge новость появляется на сайте в соответствии с публикационными датами.

## Сценарий B. Агент добавляет статью

1. Агент читает `AGENTS.md` сайта.
2. Получает `afcms context --task content`.
3. Находит подходящий тип и пример.
4. Создаёт `.md` с корректным Front Matter.
5. Запускает `afcms check` и исправляет ошибки.

## Сценарий C. Агент создаёт компонент

1. Находит похожий компонент и изучает места его использования, при необходимости через `codebase-memory`.
2. Получает контекст разработки компонента и изучает его контракт.
3. Создаёт component directory, schema, template, CSS и JS.
4. Добавляет зависимости и тесты.
5. Использует компонент в `.md.j2` или `.html.j2`.
6. Проверяет output и browser behavior.

## Сценарий D. Агент создаёт уникальную страницу

1. Уточняет доступные layouts и компоненты через `afcms context --task page-design` и выбирает `.html.j2`.
2. Создаёт уникальную структуру.
3. Использует общие design tokens и подходящие компоненты.
4. При необходимости добавляет уникальные CSS/JS.
5. Проверяет мобильную и desktop версии.
6. Не меняет обычные статьи и общие layouts без необходимости.

## Сценарий E. Смена домена

1. Владелец меняет только `site.base_url`.
2. Агент запускает проверки и сборку.
3. CMS генерирует новые canonical, sitemap, Open Graph и URL ресурсов.
4. Владелец настраивает DNS и Custom domain в GitHub Pages.
5. Проверяется опубликованный сайт.

## Сценарий F. Отложенная публикация

1. Материал имеет `status: published` и будущий `publish_at`.
2. До даты материал отсутствует в production output. В HTML страницы, которая перебирает коллекцию материалов, нет его заголовка и ссылки.
3. Scheduled workflow запускает build после наступления времени.
4. Материал появляется в output и sitemap согласно visibility.
5. При наступлении `unpublish_at` следующая сборка убирает страницу и ссылку на неё из списка материалов.

---

# 22. Приоритеты MVP и отложенные возможности

## Обязательно для MVP

- Python package и CLI;
- `site.yml`;
- strict UTF-8;
- три формата страниц;
- Front Matter и Page model;
- Jinja inheritance/includes/macros;
- layouts и partials;
- базовые components и JSON Schema;
- CSS/JS asset collection;
- URL resolver с base path;
- статический builder;
- детерминированная сборка;
- `afcms init-site --preset editorial`;
- короткий Harness с правилами работы агента (§ 15) и предметный индекс AFCMS;
- базовые offline checks;
- GitHub Actions deployment на тестовом сайте.

## После MVP

- incremental builds;
- сложный content reference system;
- собственный MCP-сервер AFCMS;
- advanced image variants и responsive images;
- visual regression suite;
- дополнительные presets;
- расширяемый Python plugin API;
- расширенная локализация;
- автоматическая миграция форматов и схем.

Не откладывать архитектурные решения, влияющие на совместимость: формат Front Matter, base URL semantics, component contract, page format detection, ID/route rules и UTF-8 policy.

---

# 23. Правила качества реализации

1. Не строить собственный Markdown parser, Jinja engine или JSON Schema implementation.
2. Не вводить обязательный Node.js runtime для Core без конкретного требования.
3. Не создавать web admin UI.
4. Не смешивать Core и код конкретного сайта.
5. Не хранить домен сайта в шаблонах и материалах.
6. Не исполнять Jinja в `.md`.
7. Не разрешать произвольные неизвестные поля компонентов по умолчанию.
8. Не подключать все CSS/JS ко всем страницам, если можно собрать только реально используемые зависимости.
9. Не допускать недетерминированных решений в build pipeline.
10. Не запускать сетевые проверки как обязательную часть offline build.
11. Не делать incremental build до корректной полной сборки.
12. Не дублировать документацию и схемы.
13. Не создавать крупный модуль без тестов его публичного контракта.
14. Не сообщать об успешной публикации, если deployment фактически не был проверен.
15. Любое изменение контракта сопровождается обновлением тестов, схем и релевантной документации.

---

# 24. Первый конкретный шаг агента

После изучения репозитория не пытайся реализовать весь документ одной серией изменений.

Первой задачей должна быть **тонкая вертикальная реализация**:

1. создать Python package `afcms`;
2. загрузить и проверить минимальный `site.yml`;
3. прочитать одну страницу `.md` с Front Matter;
4. преобразовать Markdown в HTML;
5. отрендерить HTML через Jinja layout;
6. записать результат в output directory;
7. проверить результат тестом;
8. повторить сборку с теми же входными данными и подтвердить идентичность output.

После этого добавить `.md.j2`, затем `.html.j2`, и только затем развивать компонентную систему.

**Не начинать с разработки собственного MCP-сервера AFCMS, incremental build, сложного plugin API, визуального редактора или большого набора готовых компонентов.** Сначала доказать работоспособность ядра и сквозного сценария.

---

# 25. Критерий успеха AFCMS

AFCMS успешна, если агент с коротким `AGENTS.md`, CLI и контекстом текущей задачи способен:

- понять, где находится нужный контент;
- определить доступные layouts и компоненты;
- создать или изменить материал;
- разработать уникальную страницу без ограничений заранее заданным набором блоков;
- повторно использовать код и дизайн;
- проверить ссылки, изображения, SEO и HTML;
- получить точную диагностику ошибок;
- воспроизвести сборку;
- подготовить статический deployment;
- сделать всё это, не читая весь CMS Core и не загружая в контекст лишнюю документацию.

**Главный принцип AFCMS: CMS должна адаптироваться к возможностям агента, а не заставлять агента изучать и обслуживать сложность CMS.**
