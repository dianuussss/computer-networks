# Лабораторная работа 3. Ansible и Caddy

**Вариант 2а**

[Отчёт со скриншотами](Ansible-Caddy-Lab3.pdf) · [Журнал прогона от 19 ноября](evidence/verification.txt)

В [file_crud.yml](file_crud.yml) четыре операции с файлом. [caddy_deploy.yml](caddy_deploy.yml) развёртывает страницу и добавляет `X-Lab-Managed-By`. Оба плейбука работают на локальной Linux-цели.

Для повторного прогона нужны PowerShell 7 и Docker Compose с Linux-контейнерами. Запустите [./run.ps1](run.ps1) из этой папки. Первый прогон загружает образы и устанавливает Ansible. Журнал и снимки будут записаны в `evidence/`.
