"""Database abstraction supporting AWS DynamoDB (with GSIs & Transactions) and a local JSON adapter."""

from __future__ import annotations

import copy
import json
import logging
import os
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import BotoCoreError, ClientError

from models.schemas import (
    from_dynamodb_compatible,
    to_dynamodb_compatible,
    utc_now_iso,
)

logger = logging.getLogger(__name__)


class DatabaseError(Exception):
    """Base database exception."""


class DuplicateEmailError(DatabaseError):
    """Raised when attempting to register an already existing email address."""


class SeatConflictError(DatabaseError):
    """Raised when selected seats are already booked or changed concurrently."""


class BaseDatabaseAdapter(ABC):
    """Unified persistence interface for DynamoDB and Local dev storage."""

    backend_name: str = "base"

    # --- Users ---
    @abstractmethod
    def create_user(self, user: Dict[str, Any]) -> Dict[str, Any]:
        pass

    @abstractmethod
    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        pass

    @abstractmethod
    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        pass

    @abstractmethod
    def list_users(self) -> List[Dict[str, Any]]:
        pass

    # --- Movies ---
    @abstractmethod
    def create_movie(self, movie: Dict[str, Any]) -> Dict[str, Any]:
        pass

    @abstractmethod
    def get_movie(self, movie_id: str) -> Optional[Dict[str, Any]]:
        pass

    @abstractmethod
    def list_movies(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def update_movie(self, movie_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        pass

    @abstractmethod
    def delete_movie(self, movie_id: str) -> bool:
        pass

    # --- Cinemas ---
    @abstractmethod
    def create_cinema(self, cinema: Dict[str, Any]) -> Dict[str, Any]:
        pass

    @abstractmethod
    def get_cinema(self, cinema_id: str) -> Optional[Dict[str, Any]]:
        pass

    @abstractmethod
    def list_cinemas(self, city: Optional[str] = None) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def delete_cinema(self, cinema_id: str) -> bool:
        pass

    # --- Shows ---
    @abstractmethod
    def create_show(self, show: Dict[str, Any]) -> Dict[str, Any]:
        pass

    @abstractmethod
    def get_show(self, show_id: str) -> Optional[Dict[str, Any]]:
        pass

    @abstractmethod
    def list_shows_by_movie(self, movie_id: str, show_date: Optional[str] = None) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def list_shows_by_cinema(self, cinema_id: str, show_date: Optional[str] = None) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def list_all_shows(self) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def update_show_blocked_seats(self, show_id: str, blocked_seats: List[str]) -> Optional[Dict[str, Any]]:
        pass

    @abstractmethod
    def delete_show(self, show_id: str) -> bool:
        pass

    # --- Bookings ---
    @abstractmethod
    def reserve_seats_and_create_booking(
        self,
        show_id: str,
        expected_version: int,
        seats_to_book: List[str],
        booking: Dict[str, Any],
    ) -> Dict[str, Any]:
        pass

    @abstractmethod
    def cancel_booking_and_release_seats(self, booking_id: str, user_id: str) -> Dict[str, Any]:
        pass

    @abstractmethod
    def get_booking(self, booking_id: str) -> Optional[Dict[str, Any]]:
        pass

    @abstractmethod
    def list_bookings_by_user(self, user_id: str) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def list_bookings_by_show(self, show_id: str) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def list_all_bookings(self) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def update_booking_notification(
        self,
        booking_id: str,
        sns_notified: bool,
        sns_status: str,
        sns_message_id: Optional[str] = None,
    ) -> None:
        pass


class LocalDatabaseAdapter(BaseDatabaseAdapter):
    """Thread-safe local JSON storage adapter mimicking DynamoDB conditional writes and transactions."""

    backend_name = "local"

    def __init__(self, db_path: str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        if not self.db_path.exists():
            self._write_store(self._empty_store())

    @staticmethod
    def _empty_store() -> Dict[str, Dict[str, Any]]:
        return {
            "users": {},
            "movies": {},
            "cinemas": {},
            "shows": {},
            "bookings": {},
        }

    def _read_store(self) -> Dict[str, Dict[str, Any]]:
        if not self.db_path.exists():
            return self._empty_store()
        with self.db_path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        for key in ("users", "movies", "cinemas", "shows", "bookings"):
            data.setdefault(key, {})
        return data

    def _write_store(self, data: Dict[str, Dict[str, Any]]) -> None:
        tmp_path = self.db_path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
        for attempt in range(6):
            try:
                os.replace(tmp_path, self.db_path)
                return
            except PermissionError:
                if attempt == 5:
                    with self.db_path.open("w", encoding="utf-8") as fh:
                        json.dump(data, fh, indent=2)
                    if tmp_path.exists():
                        tmp_path.unlink(missing_ok=True)
                    return
                time.sleep(0.02 * (attempt + 1))

    # --- Users ---
    def create_user(self, user: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            store = self._read_store()
            email_lower = user["email"].lower().strip()
            for existing in store["users"].values():
                if existing["email"].lower().strip() == email_lower:
                    raise DuplicateEmailError("An account with this email already exists.")
            record = copy.deepcopy(user)
            record["email"] = email_lower
            store["users"][record["user_id"]] = record
            self._write_store(store)
            return copy.deepcopy(record)

    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            rec = store["users"].get(user_id)
            return copy.deepcopy(rec) if rec else None

    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        email_lower = (email or "").lower().strip()
        with self._lock:
            store = self._read_store()
            for rec in store["users"].values():
                if rec["email"].lower().strip() == email_lower:
                    return copy.deepcopy(rec)
            return None

    def list_users(self) -> List[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            users = list(store["users"].values())
            users.sort(key=lambda u: u.get("created_at", ""), reverse=True)
            return copy.deepcopy(users)

    # --- Movies ---
    def create_movie(self, movie: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            store = self._read_store()
            record = copy.deepcopy(movie)
            store["movies"][record["movie_id"]] = record
            self._write_store(store)
            return copy.deepcopy(record)

    def get_movie(self, movie_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            rec = store["movies"].get(movie_id)
            return copy.deepcopy(rec) if rec else None

    def list_movies(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            movies = list(store["movies"].values())
            if status:
                movies = [m for m in movies if m.get("status") == status]
            movies.sort(key=lambda m: m.get("release_date", ""), reverse=True)
            return copy.deepcopy(movies)

    def update_movie(self, movie_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            if movie_id not in store["movies"]:
                return None
            store["movies"][movie_id].update(updates)
            self._write_store(store)
            return copy.deepcopy(store["movies"][movie_id])

    def delete_movie(self, movie_id: str) -> bool:
        with self._lock:
            store = self._read_store()
            if movie_id not in store["movies"]:
                return False
            del store["movies"][movie_id]
            self._write_store(store)
            return True

    # --- Cinemas ---
    def create_cinema(self, cinema: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            store = self._read_store()
            record = copy.deepcopy(cinema)
            store["cinemas"][record["cinema_id"]] = record
            self._write_store(store)
            return copy.deepcopy(record)

    def get_cinema(self, cinema_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            rec = store["cinemas"].get(cinema_id)
            return copy.deepcopy(rec) if rec else None

    def list_cinemas(self, city: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            cinemas = list(store["cinemas"].values())
            if city:
                city_lower = city.strip().lower()
                cinemas = [c for c in cinemas if c.get("city", "").strip().lower() == city_lower]
            cinemas.sort(key=lambda c: (c.get("city", ""), c.get("cinema_name", "")))
            return copy.deepcopy(cinemas)

    def delete_cinema(self, cinema_id: str) -> bool:
        with self._lock:
            store = self._read_store()
            if cinema_id not in store["cinemas"]:
                return False
            del store["cinemas"][cinema_id]
            self._write_store(store)
            return True

    # --- Shows ---
    def create_show(self, show: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            store = self._read_store()
            record = copy.deepcopy(show)
            store["shows"][record["show_id"]] = record
            self._write_store(store)
            return copy.deepcopy(record)

    def get_show(self, show_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            rec = store["shows"].get(show_id)
            return copy.deepcopy(rec) if rec else None

    def list_shows_by_movie(self, movie_id: str, show_date: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            shows = [s for s in store["shows"].values() if s.get("movie_id") == movie_id]
            if show_date:
                shows = [s for s in shows if s.get("show_date") == show_date]
            shows.sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))
            return copy.deepcopy(shows)

    def list_shows_by_cinema(self, cinema_id: str, show_date: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            shows = [s for s in store["shows"].values() if s.get("cinema_id") == cinema_id]
            if show_date:
                shows = [s for s in shows if s.get("show_date") == show_date]
            shows.sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))
            return copy.deepcopy(shows)

    def list_all_shows(self) -> List[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            shows = list(store["shows"].values())
            shows.sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))
            return copy.deepcopy(shows)

    def update_show_blocked_seats(self, show_id: str, blocked_seats: List[str]) -> Optional[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            show = store["shows"].get(show_id)
            if not show:
                return None
            booked = set(show.get("booked_seats") or [])
            cleaned_blocked = sorted(set(s for s in blocked_seats if s not in booked))
            capacity = int(show.get("seat_capacity", 96))
            show["blocked_seats"] = cleaned_blocked
            show["available_seats"] = max(0, capacity - len(booked) - len(cleaned_blocked))
            show["seat_version"] = int(show.get("seat_version", 0)) + 1
            self._write_store(store)
            return copy.deepcopy(show)

    def delete_show(self, show_id: str) -> bool:
        with self._lock:
            store = self._read_store()
            if show_id not in store["shows"]:
                return False
            del store["shows"][show_id]
            self._write_store(store)
            return True

    # --- Bookings (atomic lock-protected transactions) ---
    def reserve_seats_and_create_booking(
        self,
        show_id: str,
        expected_version: int,
        seats_to_book: List[str],
        booking: Dict[str, Any],
    ) -> Dict[str, Any]:
        with self._lock:
            store = self._read_store()
            show = store["shows"].get(show_id)
            if not show:
                raise DatabaseError("Show not found.")

            current_version = int(show.get("seat_version", 0))
            if current_version != expected_version:
                raise SeatConflictError(
                    "Seat availability changed while you were reviewing your order. Please re-select seats."
                )

            current_booked = set(show.get("booked_seats") or [])
            current_blocked = set(show.get("blocked_seats") or [])
            overlap = [s for s in seats_to_book if s in current_booked or s in current_blocked]
            if overlap:
                raise SeatConflictError(
                    f"Seats no longer available: {', '.join(overlap)}. Please choose different seats."
                )

            if int(show.get("available_seats", 0)) < len(seats_to_book):
                raise SeatConflictError("Not enough available seats remaining for this show.")

            if booking["booking_id"] in store["bookings"]:
                raise DatabaseError("Booking ID collision. Please retry.")

            new_booked = sorted(current_booked.union(seats_to_book))
            show["booked_seats"] = new_booked
            show["available_seats"] = max(0, int(show["available_seats"]) - len(seats_to_book))
            show["seat_version"] = current_version + 1

            record = copy.deepcopy(booking)
            store["bookings"][record["booking_id"]] = record
            self._write_store(store)
            return copy.deepcopy(record)

    def cancel_booking_and_release_seats(self, booking_id: str, user_id: str) -> Dict[str, Any]:
        with self._lock:
            store = self._read_store()
            booking = store["bookings"].get(booking_id)
            if not booking:
                raise DatabaseError("Booking not found.")
            if booking.get("user_id") != user_id:
                raise DatabaseError("You are not authorized to cancel this booking.")
            if booking.get("booking_status") == "CANCELLED":
                raise DatabaseError("This booking has already been cancelled.")

            show = store["shows"].get(booking["show_id"])
            if show:
                booked_set = set(show.get("booked_seats") or [])
                released = set(booking.get("selected_seats") or [])
                updated_booked = sorted(booked_set - released)
                capacity = int(show.get("seat_capacity", 96))
                blocked_count = len(show.get("blocked_seats") or [])
                show["booked_seats"] = updated_booked
                show["available_seats"] = max(0, capacity - len(updated_booked) - blocked_count)
                show["seat_version"] = int(show.get("seat_version", 0)) + 1

            booking["booking_status"] = "CANCELLED"
            booking["cancelled_at"] = utc_now_iso()
            self._write_store(store)
            return copy.deepcopy(booking)

    def get_booking(self, booking_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            rec = store["bookings"].get(booking_id)
            return copy.deepcopy(rec) if rec else None

    def list_bookings_by_user(self, user_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            items = [b for b in store["bookings"].values() if b.get("user_id") == user_id]
            items.sort(key=lambda b: b.get("created_at", ""), reverse=True)
            return copy.deepcopy(items)

    def list_bookings_by_show(self, show_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            items = [b for b in store["bookings"].values() if b.get("show_id") == show_id]
            items.sort(key=lambda b: b.get("created_at", ""), reverse=True)
            return copy.deepcopy(items)

    def list_all_bookings(self) -> List[Dict[str, Any]]:
        with self._lock:
            store = self._read_store()
            items = list(store["bookings"].values())
            items.sort(key=lambda b: b.get("created_at", ""), reverse=True)
            return copy.deepcopy(items)

    def update_booking_notification(
        self,
        booking_id: str,
        sns_notified: bool,
        sns_status: str,
        sns_message_id: Optional[str] = None,
    ) -> None:
        with self._lock:
            store = self._read_store()
            if booking_id in store["bookings"]:
                store["bookings"][booking_id]["sns_notified"] = sns_notified
                store["bookings"][booking_id]["sns_status"] = sns_status
                store["bookings"][booking_id]["sns_message_id"] = sns_message_id
                self._write_store(store)


class DynamoDBAdapter(BaseDatabaseAdapter):
    """AWS DynamoDB adapter using Boto3, GSIs (zero Scan on normal reads), and TransactWriteItems."""

    backend_name = "dynamodb"

    def __init__(
        self,
        region_name: str,
        table_prefix: str = "MovieMagic_",
        endpoint_url: Optional[str] = None,
    ) -> None:
        kwargs: Dict[str, Any] = {"region_name": region_name}
        if endpoint_url:
            kwargs["endpoint_url"] = endpoint_url

        self.dynamodb = boto3.resource("dynamodb", **kwargs)
        self.client = boto3.client("dynamodb", **kwargs)
        self.prefix = table_prefix

        self.users_table_name = f"{table_prefix}Users"
        self.movies_table_name = f"{table_prefix}Movies"
        self.cinemas_table_name = f"{table_prefix}Cinemas"
        self.shows_table_name = f"{table_prefix}Shows"
        self.bookings_table_name = f"{table_prefix}Bookings"

        self.users_table = self.dynamodb.Table(self.users_table_name)
        self.movies_table = self.dynamodb.Table(self.movies_table_name)
        self.cinemas_table = self.dynamodb.Table(self.cinemas_table_name)
        self.shows_table = self.dynamodb.Table(self.shows_table_name)
        self.bookings_table = self.dynamodb.Table(self.bookings_table_name)

    def _query_all(self, table, **query_kwargs) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        resp = table.query(**query_kwargs)
        items.extend(resp.get("Items", []))
        while "LastEvaluatedKey" in resp:
            query_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
            resp = table.query(**query_kwargs)
            items.extend(resp.get("Items", []))
        return [from_dynamodb_compatible(item) for item in items]

    # --- Users ---
    def create_user(self, user: Dict[str, Any]) -> Dict[str, Any]:
        email_lower = user["email"].lower().strip()
        record = dict(user)
        record["email"] = email_lower
        record["entity_type"] = "USER"
        lock_item = {
            "user_id": f"EMAIL#{email_lower}",
            "email": email_lower,
            "entity_type": "EMAIL_LOCK",
            "owner_user_id": record["user_id"],
            "created_at": record["created_at"],
        }
        try:
            self.client.transact_write_items(
                TransactItems=[
                    {
                        "Put": {
                            "TableName": self.users_table_name,
                            "Item": self._serialize_low_level(record),
                            "ConditionExpression": "attribute_not_exists(user_id)",
                        }
                    },
                    {
                        "Put": {
                            "TableName": self.users_table_name,
                            "Item": self._serialize_low_level(lock_item),
                            "ConditionExpression": "attribute_not_exists(user_id)",
                        }
                    },
                ]
            )
            return record
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code == "TransactionCanceledException":
                reasons = exc.response.get("CancellationReasons", [])
                if len(reasons) > 1 and reasons[1].get("Code") == "ConditionalCheckFailed":
                    raise DuplicateEmailError("An account with this email already exists.") from exc
                raise DuplicateEmailError("An account with this email or ID already exists.") from exc
            logger.exception("DynamoDB create_user failed")
            raise DatabaseError("Unable to create user account in DynamoDB.") from exc

    def _serialize_low_level(self, item: Dict[str, Any]) -> Dict[str, Any]:
        from boto3.dynamodb.types import TypeSerializer

        serializer = TypeSerializer()
        compat = to_dynamodb_compatible(item)
        return {k: serializer.serialize(v) for k, v in compat.items()}

    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        if not user_id or user_id.startswith("EMAIL#"):
            return None
        try:
            resp = self.users_table.get_item(Key={"user_id": user_id})
            item = resp.get("Item")
            return from_dynamodb_compatible(item) if item else None
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB get_user_by_id failed")
            raise DatabaseError("Failed to retrieve user.") from exc

    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        email_lower = (email or "").lower().strip()
        try:
            items = self._query_all(
                self.users_table,
                IndexName="EmailIndex",
                KeyConditionExpression=Key("email").eq(email_lower),
            )
            for item in items:
                if not item["user_id"].startswith("EMAIL#"):
                    return item
            return None
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB get_user_by_email failed")
            raise DatabaseError("Failed to query user by email.") from exc

    def list_users(self) -> List[Dict[str, Any]]:
        try:
            return self._query_all(
                self.users_table,
                IndexName="EntityIndex",
                KeyConditionExpression=Key("entity_type").eq("USER"),
                ScanIndexForward=False,
            )
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB list_users failed")
            raise DatabaseError("Failed to list users.") from exc

    # --- Movies ---
    def create_movie(self, movie: Dict[str, Any]) -> Dict[str, Any]:
        record = dict(movie)
        record.setdefault("entity_type", "MOVIE")
        try:
            self.movies_table.put_item(
                Item=to_dynamodb_compatible(record),
                ConditionExpression="attribute_not_exists(movie_id)",
            )
            return record
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB create_movie failed")
            raise DatabaseError("Failed to save movie.") from exc

    def get_movie(self, movie_id: str) -> Optional[Dict[str, Any]]:
        try:
            resp = self.movies_table.get_item(Key={"movie_id": movie_id})
            item = resp.get("Item")
            return from_dynamodb_compatible(item) if item else None
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB get_movie failed")
            raise DatabaseError("Failed to fetch movie.") from exc

    def list_movies(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        try:
            if status:
                return self._query_all(
                    self.movies_table,
                    IndexName="StatusIndex",
                    KeyConditionExpression=Key("status").eq(status),
                    ScanIndexForward=False,
                )
            now_showing = self._query_all(
                self.movies_table,
                IndexName="StatusIndex",
                KeyConditionExpression=Key("status").eq("now_showing"),
                ScanIndexForward=False,
            )
            coming_soon = self._query_all(
                self.movies_table,
                IndexName="StatusIndex",
                KeyConditionExpression=Key("status").eq("coming_soon"),
                ScanIndexForward=False,
            )
            combined = now_showing + coming_soon
            combined.sort(key=lambda m: m.get("release_date", ""), reverse=True)
            return combined
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB list_movies failed")
            raise DatabaseError("Failed to list movies.") from exc

    def update_movie(self, movie_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not updates:
            return self.get_movie(movie_id)
        expr_parts = []
        expr_names = {}
        expr_values = {}
        for idx, (k, v) in enumerate(updates.items()):
            name_ph = f"#f{idx}"
            val_ph = f":v{idx}"
            expr_names[name_ph] = k
            expr_values[val_ph] = to_dynamodb_compatible(v)
            expr_parts.append(f"{name_ph} = {val_ph}")
        try:
            resp = self.movies_table.update_item(
                Key={"movie_id": movie_id},
                UpdateExpression="SET " + ", ".join(expr_parts),
                ExpressionAttributeNames=expr_names,
                ExpressionAttributeValues=expr_values,
                ConditionExpression="attribute_exists(movie_id)",
                ReturnValues="ALL_NEW",
            )
            return from_dynamodb_compatible(resp.get("Attributes"))
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return None
            logger.exception("DynamoDB update_movie failed")
            raise DatabaseError("Failed to update movie.") from exc

    def delete_movie(self, movie_id: str) -> bool:
        try:
            self.movies_table.delete_item(
                Key={"movie_id": movie_id},
                ConditionExpression="attribute_exists(movie_id)",
            )
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            logger.exception("DynamoDB delete_movie failed")
            raise DatabaseError("Failed to delete movie.") from exc

    # --- Cinemas ---
    def create_cinema(self, cinema: Dict[str, Any]) -> Dict[str, Any]:
        record = dict(cinema)
        record["entity_type"] = "CINEMA"
        try:
            self.cinemas_table.put_item(
                Item=to_dynamodb_compatible(record),
                ConditionExpression="attribute_not_exists(cinema_id)",
            )
            return record
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB create_cinema failed")
            raise DatabaseError("Failed to save cinema.") from exc

    def get_cinema(self, cinema_id: str) -> Optional[Dict[str, Any]]:
        try:
            resp = self.cinemas_table.get_item(Key={"cinema_id": cinema_id})
            item = resp.get("Item")
            return from_dynamodb_compatible(item) if item else None
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB get_cinema failed")
            raise DatabaseError("Failed to fetch cinema.") from exc

    def list_cinemas(self, city: Optional[str] = None) -> List[Dict[str, Any]]:
        try:
            if city:
                return self._query_all(
                    self.cinemas_table,
                    IndexName="CityIndex",
                    KeyConditionExpression=Key("city").eq(city.strip()),
                )
            return self._query_all(
                self.cinemas_table,
                IndexName="EntityIndex",
                KeyConditionExpression=Key("entity_type").eq("CINEMA"),
            )
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB list_cinemas failed")
            raise DatabaseError("Failed to list cinemas.") from exc

    def delete_cinema(self, cinema_id: str) -> bool:
        try:
            self.cinemas_table.delete_item(
                Key={"cinema_id": cinema_id},
                ConditionExpression="attribute_exists(cinema_id)",
            )
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise DatabaseError("Failed to delete cinema.") from exc

    # --- Shows ---
    def create_show(self, show: Dict[str, Any]) -> Dict[str, Any]:
        record = dict(show)
        record["entity_type"] = "SHOW"
        try:
            self.shows_table.put_item(
                Item=to_dynamodb_compatible(record),
                ConditionExpression="attribute_not_exists(show_id)",
            )
            return record
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB create_show failed")
            raise DatabaseError("Failed to create show.") from exc

    def get_show(self, show_id: str) -> Optional[Dict[str, Any]]:
        try:
            resp = self.shows_table.get_item(Key={"show_id": show_id}, ConsistentRead=True)
            item = resp.get("Item")
            return from_dynamodb_compatible(item) if item else None
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB get_show failed")
            raise DatabaseError("Failed to fetch show.") from exc

    def list_shows_by_movie(self, movie_id: str, show_date: Optional[str] = None) -> List[Dict[str, Any]]:
        try:
            key_cond = Key("movie_id").eq(movie_id)
            if show_date:
                key_cond = key_cond & Key("show_date").eq(show_date)
            shows = self._query_all(
                self.shows_table,
                IndexName="MovieShowsIndex",
                KeyConditionExpression=key_cond,
            )
            shows.sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))
            return shows
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB list_shows_by_movie failed")
            raise DatabaseError("Failed to query movie shows.") from exc

    def list_shows_by_cinema(self, cinema_id: str, show_date: Optional[str] = None) -> List[Dict[str, Any]]:
        try:
            key_cond = Key("cinema_id").eq(cinema_id)
            if show_date:
                key_cond = key_cond & Key("show_date").eq(show_date)
            shows = self._query_all(
                self.shows_table,
                IndexName="CinemaShowsIndex",
                KeyConditionExpression=key_cond,
            )
            shows.sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))
            return shows
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB list_shows_by_cinema failed")
            raise DatabaseError("Failed to query cinema shows.") from exc

    def list_all_shows(self) -> List[Dict[str, Any]]:
        try:
            shows = self._query_all(
                self.shows_table,
                IndexName="EntityIndex",
                KeyConditionExpression=Key("entity_type").eq("SHOW"),
            )
            shows.sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))
            return shows
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB list_all_shows failed")
            raise DatabaseError("Failed to list shows.") from exc

    def update_show_blocked_seats(self, show_id: str, blocked_seats: List[str]) -> Optional[Dict[str, Any]]:
        show = self.get_show(show_id)
        if not show:
            return None
        booked = set(show.get("booked_seats") or [])
        cleaned_blocked = sorted(set(s for s in blocked_seats if s not in booked))
        capacity = int(show.get("seat_capacity", 96))
        available = max(0, capacity - len(booked) - len(cleaned_blocked))
        expected_version = int(show.get("seat_version", 0))
        try:
            resp = self.shows_table.update_item(
                Key={"show_id": show_id},
                UpdateExpression="SET blocked_seats = :blk, available_seats = :avail, seat_version = :nv",
                ConditionExpression="attribute_exists(show_id) AND seat_version = :ev",
                ExpressionAttributeValues=to_dynamodb_compatible(
                    {
                        ":blk": cleaned_blocked,
                        ":avail": available,
                        ":nv": expected_version + 1,
                        ":ev": expected_version,
                    }
                ),
                ReturnValues="ALL_NEW",
            )
            return from_dynamodb_compatible(resp.get("Attributes"))
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise SeatConflictError("Show was updated concurrently. Please try again.") from exc
            raise DatabaseError("Failed to update blocked seats.") from exc

    def delete_show(self, show_id: str) -> bool:
        try:
            self.shows_table.delete_item(
                Key={"show_id": show_id},
                ConditionExpression="attribute_exists(show_id)",
            )
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise DatabaseError("Failed to delete show.") from exc

    # --- Bookings (DynamoDB TransactWriteItems for double-booking prevention) ---
    def reserve_seats_and_create_booking(
        self,
        show_id: str,
        expected_version: int,
        seats_to_book: List[str],
        booking: Dict[str, Any],
    ) -> Dict[str, Any]:
        show = self.get_show(show_id)
        if not show:
            raise DatabaseError("Show not found.")
        if int(show.get("seat_version", 0)) != expected_version:
            raise SeatConflictError(
                "Seat availability changed while you were reviewing your booking. Please re-select seats."
            )

        current_booked = set(show.get("booked_seats") or [])
        current_blocked = set(show.get("blocked_seats") or [])
        overlap = [s for s in seats_to_book if s in current_booked or s in current_blocked]
        if overlap:
            raise SeatConflictError(
                f"Seats already booked or unavailable: {', '.join(overlap)}"
            )

        new_booked = sorted(current_booked.union(seats_to_book))
        new_available = max(0, int(show.get("available_seats", 0)) - len(seats_to_book))
        booking_record = dict(booking)
        booking_record["entity_type"] = "BOOKING"

        try:
            self.client.transact_write_items(
                TransactItems=[
                    {
                        "Update": {
                            "TableName": self.shows_table_name,
                            "Key": self._serialize_low_level({"show_id": show_id}),
                            "UpdateExpression": (
                                "SET booked_seats = :bs, available_seats = :avail, seat_version = :nv"
                            ),
                            "ConditionExpression": (
                                "attribute_exists(show_id) AND seat_version = :ev AND available_seats >= :cnt"
                            ),
                            "ExpressionAttributeValues": self._serialize_low_level(
                                {
                                    ":bs": new_booked,
                                    ":avail": new_available,
                                    ":nv": expected_version + 1,
                                    ":ev": expected_version,
                                    ":cnt": len(seats_to_book),
                                }
                            ),
                        }
                    },
                    {
                        "Put": {
                            "TableName": self.bookings_table_name,
                            "Item": self._serialize_low_level(booking_record),
                            "ConditionExpression": "attribute_not_exists(booking_id)",
                        }
                    },
                ]
            )
            return booking_record
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code == "TransactionCanceledException":
                raise SeatConflictError(
                    "Selected seats were reserved by another user just now. Please choose different seats."
                ) from exc
            logger.exception("DynamoDB transact_write_items failed")
            raise DatabaseError("Unable to confirm booking due to database error.") from exc

    def cancel_booking_and_release_seats(self, booking_id: str, user_id: str) -> Dict[str, Any]:
        booking = self.get_booking(booking_id)
        if not booking:
            raise DatabaseError("Booking not found.")
        if booking.get("user_id") != user_id:
            raise DatabaseError("You are not authorized to cancel this booking.")
        if booking.get("booking_status") == "CANCELLED":
            raise DatabaseError("Booking is already cancelled.")

        show = self.get_show(booking["show_id"])
        cancelled_at = utc_now_iso()
        transact_items: List[Dict[str, Any]] = [
            {
                "Update": {
                    "TableName": self.bookings_table_name,
                    "Key": self._serialize_low_level({"booking_id": booking_id}),
                    "UpdateExpression": "SET booking_status = :cancelled, cancelled_at = :ts",
                    "ConditionExpression": "attribute_exists(booking_id) AND booking_status = :confirmed",
                    "ExpressionAttributeValues": self._serialize_low_level(
                        {
                            ":cancelled": "CANCELLED",
                            ":confirmed": "CONFIRMED",
                            ":ts": cancelled_at,
                        }
                    ),
                }
            }
        ]
        if show:
            booked_set = set(show.get("booked_seats") or [])
            released = set(booking.get("selected_seats") or [])
            updated_booked = sorted(booked_set - released)
            capacity = int(show.get("seat_capacity", 96))
            blocked_count = len(show.get("blocked_seats") or [])
            updated_avail = max(0, capacity - len(updated_booked) - blocked_count)
            exp_ver = int(show.get("seat_version", 0))
            transact_items.append(
                {
                    "Update": {
                        "TableName": self.shows_table_name,
                        "Key": self._serialize_low_level({"show_id": show["show_id"]}),
                        "UpdateExpression": (
                            "SET booked_seats = :bs, available_seats = :avail, seat_version = :nv"
                        ),
                        "ConditionExpression": "attribute_exists(show_id) AND seat_version = :ev",
                        "ExpressionAttributeValues": self._serialize_low_level(
                            {
                                ":bs": updated_booked,
                                ":avail": updated_avail,
                                ":nv": exp_ver + 1,
                                ":ev": exp_ver,
                            }
                        ),
                    }
                }
            )

        try:
            self.client.transact_write_items(TransactItems=transact_items)
            booking["booking_status"] = "CANCELLED"
            booking["cancelled_at"] = cancelled_at
            return booking
        except ClientError as exc:
            logger.exception("DynamoDB cancel_booking failed")
            raise DatabaseError("Unable to cancel booking right now. Please retry.") from exc

    def get_booking(self, booking_id: str) -> Optional[Dict[str, Any]]:
        try:
            resp = self.bookings_table.get_item(Key={"booking_id": booking_id})
            item = resp.get("Item")
            return from_dynamodb_compatible(item) if item else None
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB get_booking failed")
            raise DatabaseError("Failed to fetch booking.") from exc

    def list_bookings_by_user(self, user_id: str) -> List[Dict[str, Any]]:
        try:
            return self._query_all(
                self.bookings_table,
                IndexName="UserBookingsIndex",
                KeyConditionExpression=Key("user_id").eq(user_id),
                ScanIndexForward=False,
            )
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB list_bookings_by_user failed")
            raise DatabaseError("Failed to fetch user bookings.") from exc

    def list_bookings_by_show(self, show_id: str) -> List[Dict[str, Any]]:
        try:
            return self._query_all(
                self.bookings_table,
                IndexName="ShowBookingsIndex",
                KeyConditionExpression=Key("show_id").eq(show_id),
                ScanIndexForward=False,
            )
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB list_bookings_by_show failed")
            raise DatabaseError("Failed to fetch show bookings.") from exc

    def list_all_bookings(self) -> List[Dict[str, Any]]:
        try:
            return self._query_all(
                self.bookings_table,
                IndexName="EntityIndex",
                KeyConditionExpression=Key("entity_type").eq("BOOKING"),
                ScanIndexForward=False,
            )
        except (ClientError, BotoCoreError) as exc:
            logger.exception("DynamoDB list_all_bookings failed")
            raise DatabaseError("Failed to list bookings.") from exc

    def update_booking_notification(
        self,
        booking_id: str,
        sns_notified: bool,
        sns_status: str,
        sns_message_id: Optional[str] = None,
    ) -> None:
        try:
            self.bookings_table.update_item(
                Key={"booking_id": booking_id},
                UpdateExpression="SET sns_notified = :n, sns_status = :s, sns_message_id = :m",
                ExpressionAttributeValues={
                    ":n": sns_notified,
                    ":s": sns_status,
                    ":m": sns_message_id or "",
                },
            )
        except (ClientError, BotoCoreError):
            logger.exception("Failed to update SNS notification status on booking %s", booking_id)


def create_database_adapter(config: Dict[str, Any]) -> BaseDatabaseAdapter:
    """Instantiate the configured database backend ('local' or 'dynamodb')."""
    backend = str(config.get("DB_BACKEND", "local")).lower()
    if backend == "dynamodb":
        return DynamoDBAdapter(
            region_name=config.get("AWS_REGION", "us-east-1"),
            table_prefix=config.get("DYNAMODB_TABLE_PREFIX", "MovieMagic_"),
            endpoint_url=config.get("DYNAMODB_ENDPOINT_URL"),
        )
    return LocalDatabaseAdapter(db_path=config["LOCAL_DB_PATH"])
