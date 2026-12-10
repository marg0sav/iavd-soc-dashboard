# Развёртывание SOC Dashboard

Команды выполняются из корня репозитория.

## Docker Compose

```bash
docker compose up -d --build --wait
docker compose logs -f dashboard
```

Дашборд доступен на `http://127.0.0.1:5000/`. Хостовый порт можно переопределить через `SOC_DASHBOARD_PORT`.

Для запуска опубликованного образа задайте `SOC_DASHBOARD_IMAGE` и выполните `docker compose up -d --no-build --pull always --wait`.

## Kubernetes и CD

После CI-тестов соберите образ и опубликуйте его с тегом коммита. Замените `registry.example.com/iavd/soc-dashboard` адресом своего реестра.

```bash
IMAGE="registry.example.com/iavd/soc-dashboard:$(git rev-parse HEAD)"
docker build -t "$IMAGE" .
docker push "$IMAGE"

sed "s|registry.example.com/iavd/soc-dashboard:git-sha|$IMAGE|" deploy/k8s.yaml | kubectl apply -f -
kubectl rollout status deployment/soc-dashboard --timeout=180s
kubectl port-forward service/soc-dashboard 5000:5000
```

Манифест создаёт `Deployment` с одной репликой и внутренний `Service`. Стратегия `Recreate` заменяет pod с коротким перерывом в работе и сбросом текущих сессий Taipy. Для отката используйте `kubectl rollout undo deployment/soc-dashboard`.

## Данные и модели

В образ входят основной и тестовый датасеты, Excel с группами карточек и модели `model1`, `model2`, `model3` с метаданными и метриками. Для расчёта ML по группам дополнительно смонтируйте `iavd_ml_dataset.parquet` в `/app/data/iavd_ml_dataset.parquet` с правами на чтение для UID `10001`.
