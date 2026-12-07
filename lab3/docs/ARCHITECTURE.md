# Архітектура

```mermaid
flowchart LR
    E[Емулятор] --> A[API Gateway]
    A --> I[Lambda ingest]
    I --> Q[SQS]
    Q --> P[Lambda processor]
    Q -->|Після 3 невдалих отримань| F[DLQ]
    P --> R[(RDS MySQL)]
    P --> D[(DynamoDB)]
    I -->|Підписаний PUT URL| E
    E -->|Зображення| S[(S3)]
    C[Клієнт] -->|GET history| A
    A --> H[Lambda history]
    H --> R
    H --> D
    H -->|Підписаний GET URL| A
    C -->|Читання зображення за URL| S
```

Емулятор надсилає вимірювання через HTTP API. Lambda ingest перевіряє ключ і формат повідомлення та передає його до SQS. Lambda processor запускається за подіями черги, перевіряє значення та записує дані в MySQL і DynamoDB. Некоректні повідомлення після трьох невдалих отримань переходять до DLQ.

Клієнт отримує історію через той самий API Gateway. Lambda history читає MySQL або DynamoDB. Зображення камери зберігаються окремо в S3; через чергу передається лише ключ об'єкта.

MySQL та дві функції зберігання знаходяться в приватній VPC. Для DynamoDB використано Gateway VPC Endpoint. CloudWatch зберігає журнали функцій. Усі ресурси створюються Terraform.
