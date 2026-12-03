---
name: component-development
description: Применяй для задачи component-development на сайте AFCMS.
---

Вызови afcms context --task component. Изучи schema.json и примеры аналога. Объяви зависимости в component.yml, описывай параметры схемой и размещай стили в пространстве имён компонента. ES Module экспортирует mount(root, props). Проверь два экземпляра, ошибки консоли и afcms check.

Проверьте templates, data_files и collections в контексте. Общую разметку вынесите в partial, вывод с параметрами в macro, блок со схемой и ресурсами в component. Архив и главная используют одну коллекцию на выбранном срезе. В Markdown вставляйте HTML отдельным блоком без отступа в четыре пробела, а текст из данных экранируйте для соответствующего формата.

Для режима чтения и уведомления о cookie используйте готовый проект из `afcms init-site --preset accessible`. Подключение к своему layout и команды проверки описаны в AFCMS-CLI.md, раздел «Версия для слабовидящих и cookie».
