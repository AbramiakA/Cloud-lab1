# Архітектура

```mermaid
flowchart LR
    E[Емулятор] --> A[API Gateway]
    A --> I[Lambda ingest]
    I -->|Вимірювання та метадані камери| Q[SQS]
    Q --> P[Lambda processor]
    Q -->|Після 3 невдалих отримань| F[DLQ]
    P --> R[(RDS MySQL)]
    P --> D[(DynamoDB)]
    I -->|Підписаний PUT URL через API| E
    E -->|Зображення| S[(S3)]
    C[Клієнт] -->|GET history| A
    A --> H[Lambda history]
    H --> R
    H --> D
    H -->|Історія та GET URL для камери| A
    A -->|Відповідь| C
    C -->|Читання зображення за URL| S
```

Емулятор надсилає вимірювання через API Gateway. Lambda ingest перевіряє ключ і дані та передає повідомлення в SQS. Lambda processor отримує повідомлення з черги, визначає аномалії та записує дані в MySQL і DynamoDB. Після трьох невдалих отримань повідомлення переміщується в DLQ.

Lambda history читає дані з вибраної бази через той самий API Gateway. Зображення зберігаються в S3, а через чергу передаються їхні метадані та `object_key`.

MySQL розміщена в приватній VPC, до якої підключені processor та history. Для доступу до DynamoDB використано Gateway VPC Endpoint. Журнали функцій зберігаються в CloudWatch. Усі хмарні ресурси описані в Terraform.