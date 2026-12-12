# Лабораторная №4. Kubernetes

Приложение заметок из лабораторной №2 работает в одноузловом Minikube.
Nginx принимает запросы на NodePort `30080` и пересылает их в Spring Boot (`app:8080`).
Приложение подключается к PostgreSQL (`db:5432`). Сервисы `app` и `db` доступны внутри кластера.
За Pod приложения и Nginx отвечают два Deployment, за PostgreSQL — StatefulSet с томом на 1 ГиБ.
Проверка готовности `/health` выполняет SQL-запрос к БД.

## Запуск

Требования для запуска: Docker, Minikube, kubectl, Bash, OpenSSL, curl и Python 3. При первой сборке
тянутся системные компоненты Kubernetes, включая CoreDNS и API Server.
Проверено на Ubuntu 24.04 с Minikube 1.39.0 и Kubernetes 1.37.0.
Выполняйте команды из корня проекта от пользователя с доступом к Docker.

```bash
export PATH="$HOME/.local/bin:$PATH"
minikube start -p lab4 --driver=docker --container-runtime=docker \
  --cpus=3 --memory=4096 --kubernetes-version=v1.37.0
bash scripts/deploy.sh
```

Скрипт собирает образ с тестами в Docker профиля `lab4`, создаёт namespace `notes`,
генерирует пароль БД в Secret `db-password`, применяет манифесты из `k8s/` и ждёт готовности.
Повторный запуск обновляет приложение, сохраняя пароль и том PostgreSQL.

## Проверка

```bash
kubectl --context=lab4 -n notes get pods,svc,pvc
URL="http://$(minikube -p lab4 ip):30080"
curl -i "$URL/health"
curl -i "$URL/notes"
python3 scripts/verify.py
```

Ожидаемый результат — три Pod в состоянии `1/1 Running`, PVC `pgdata-db-0` в состоянии `Bound`
и ответ `HTTP 200` с `{"status":"UP"}` на запрос к `/health`. Откройте адрес из вывода
`deploy.sh` в браузере на машине с Minikube, добавьте и удалите заметку.

### Автоматическое восстановление

```bash
python3 scripts/verify.py --recovery
```

Тест создаёт заметку и по очереди удаляет Pod приложения, Nginx и PostgreSQL.
После каждого удаления он ждёт готовности нового Pod, сравнивает UID и читает заметку через Nginx.
До и после восстановления тест сверяет запись в PostgreSQL через `psql`.
В конце он проверяет, что PVC и том остались прежними, и удаляет тестовую заметку.
При одной реплике сервис ненадолго перестаёт отвечать во время восстановления.

## Остановка и повторный запуск

```bash
minikube stop -p lab4
minikube start -p lab4
kubectl --context=lab4 -n notes wait --for=condition=Ready pod --all --timeout=240s
```

Данные сохраняются на томе внутри профиля. Удаление профиля или namespace удалит и данные.

## Скриншоты

[Ресурсы Kubernetes](docs/screenshots/cluster.png) · [Запросы через Nginx](docs/screenshots/health.png) · [Приложение](docs/screenshots/application.png) · [Восстановление](docs/screenshots/recovery.png)
