"""Create Amazon DynamoDB tables and Global Secondary Indexes for Movie Magic."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import Config  # noqa: E402


def get_table_definitions(prefix: str):
    return [
        {
            "TableName": f"{prefix}Users",
            "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "email", "AttributeType": "S"},
                {"AttributeName": "entity_type", "AttributeType": "S"},
                {"AttributeName": "created_at", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "EmailIndex",
                    "KeySchema": [{"AttributeName": "email", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "EntityIndex",
                    "KeySchema": [
                        {"AttributeName": "entity_type", "KeyType": "HASH"},
                        {"AttributeName": "created_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": f"{prefix}Movies",
            "KeySchema": [{"AttributeName": "movie_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "movie_id", "AttributeType": "S"},
                {"AttributeName": "status", "AttributeType": "S"},
                {"AttributeName": "release_date", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "StatusIndex",
                    "KeySchema": [
                        {"AttributeName": "status", "KeyType": "HASH"},
                        {"AttributeName": "release_date", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": f"{prefix}Cinemas",
            "KeySchema": [{"AttributeName": "cinema_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "cinema_id", "AttributeType": "S"},
                {"AttributeName": "city", "AttributeType": "S"},
                {"AttributeName": "entity_type", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "CityIndex",
                    "KeySchema": [{"AttributeName": "city", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "EntityIndex",
                    "KeySchema": [{"AttributeName": "entity_type", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": f"{prefix}Shows",
            "KeySchema": [{"AttributeName": "show_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "show_id", "AttributeType": "S"},
                {"AttributeName": "movie_id", "AttributeType": "S"},
                {"AttributeName": "cinema_id", "AttributeType": "S"},
                {"AttributeName": "show_date", "AttributeType": "S"},
                {"AttributeName": "entity_type", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "MovieShowsIndex",
                    "KeySchema": [
                        {"AttributeName": "movie_id", "KeyType": "HASH"},
                        {"AttributeName": "show_date", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "CinemaShowsIndex",
                    "KeySchema": [
                        {"AttributeName": "cinema_id", "KeyType": "HASH"},
                        {"AttributeName": "show_date", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "EntityIndex",
                    "KeySchema": [
                        {"AttributeName": "entity_type", "KeyType": "HASH"},
                        {"AttributeName": "show_date", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
        {
            "TableName": f"{prefix}Bookings",
            "KeySchema": [{"AttributeName": "booking_id", "KeyType": "HASH"}],
            "AttributeDefinitions": [
                {"AttributeName": "booking_id", "AttributeType": "S"},
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "show_id", "AttributeType": "S"},
                {"AttributeName": "entity_type", "AttributeType": "S"},
                {"AttributeName": "created_at", "AttributeType": "S"},
            ],
            "GlobalSecondaryIndexes": [
                {
                    "IndexName": "UserBookingsIndex",
                    "KeySchema": [
                        {"AttributeName": "user_id", "KeyType": "HASH"},
                        {"AttributeName": "created_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "ShowBookingsIndex",
                    "KeySchema": [
                        {"AttributeName": "show_id", "KeyType": "HASH"},
                        {"AttributeName": "created_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": "EntityIndex",
                    "KeySchema": [
                        {"AttributeName": "entity_type", "KeyType": "HASH"},
                        {"AttributeName": "created_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
            "BillingMode": "PAY_PER_REQUEST",
        },
    ]


def create_tables() -> None:
    kwargs = {"region_name": Config.AWS_REGION}
    if Config.DYNAMODB_ENDPOINT_URL:
        kwargs["endpoint_url"] = Config.DYNAMODB_ENDPOINT_URL

    client = boto3.client("dynamodb", **kwargs)
    prefix = os.getenv("DYNAMODB_TABLE_PREFIX", Config.DYNAMODB_TABLE_PREFIX)

    for definition in get_table_definitions(prefix):
        table_name = definition["TableName"]
        try:
            client.create_table(**definition)
            print(f"[CREATE] Creating table {table_name}...")
            waiter = client.get_waiter("table_exists")
            waiter.wait(TableName=table_name)
            print(f"[ACTIVE] Table {table_name} is active.")
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ResourceInUseException":
                print(f"[EXISTS] Table {table_name} already exists.")
            else:
                raise


if __name__ == "__main__":
    create_tables()
