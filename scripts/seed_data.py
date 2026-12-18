"""Idempotent database seeder for Movie Magic (works with Local adapter and DynamoDB)."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from werkzeug.security import generate_password_hash

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import Config  # noqa: E402
from models.schemas import TOTAL_THEATER_SEATS, utc_now_iso  # noqa: E402
from services.dynamodb_service import BaseDatabaseAdapter, DuplicateEmailError, create_database_adapter  # noqa: E402


SAMPLE_MOVIES = [
    {
        "movie_id": "mov_avatar_01",
        "title": "Avatar: Fire and Ash",
        "genre": "Sci-Fi, Adventure",
        "language": "English",
        "duration": "3h 12m",
        "rating": 9.4,
        "certification": "UA 13+",
        "formats": "IMAX 3D, Dolby Atmos, 4DX",
        "industry": "Hollywood",
        "description": "Jake Sully and Neytiri journey beyond Pandora's oceans to confront the fierce Ash People, a volcanic Na'vi clan led by Varang.",
        "cast_crew": "Directed by James Cameron • Starring Sam Worthington, Zoe Saldana, Sigourney Weaver",
        "trailer_url": "https://www.youtube.com/watch?v=d9MyW72ELq0",
        "poster_url": "/static/images/posters/poster_avatar.svg",
        "release_date": "2026-12-12",
        "status": "now_showing",
        "is_trending": True,
        "is_recommended": True,
    },
    {
        "movie_id": "mov_avengers_02",
        "title": "Avengers: Doomsday",
        "genre": "Action, Sci-Fi",
        "language": "English",
        "duration": "2h 54m",
        "rating": 9.3,
        "certification": "UA 13+",
        "formats": "IMAX 3D, 4DX, 2D",
        "industry": "Marvel",
        "description": "Earth's Mightiest Heroes reunite across collapsing multiverses to stop Doctor Doom from rewriting reality itself.",
        "cast_crew": "Directed by Russo Brothers • Marvel Studios • Starring Robert Downey Jr., Pedro Pascal, Chris Hemsworth",
        "trailer_url": "https://www.youtube.com/watch?v=TcMBFSGVi1c",
        "poster_url": "/static/images/posters/poster_avengers.svg",
        "release_date": "2026-12-10",
        "status": "now_showing",
        "is_trending": True,
        "is_recommended": True,
    },
    {
        "movie_id": "mov_pushpa2_13",
        "title": "Pushpa 2: The Rule",
        "genre": "Action, Drama",
        "language": "Telugu",
        "duration": "3h 15m",
        "rating": 9.2,
        "certification": "UA 16+",
        "formats": "IMAX 2D, Dolby Atmos, 4DX",
        "industry": "Indian",
        "description": "Pushpa Raj expands his red sandalwood syndicate across international borders while facing fierce rivalry and political power.",
        "cast_crew": "Directed by Sukumar • Starring Allu Arjun, Rashmika Mandanna, Fahadh Faasil",
        "trailer_url": "https://www.youtube.com/watch?v=g3JUbgOHgdw",
        "poster_url": "/static/images/posters/poster_13.svg",
        "release_date": "2026-12-05",
        "status": "now_showing",
        "is_trending": True,
        "is_recommended": True,
    },
    {
        "movie_id": "mov_spiderman_03",
        "title": "Spider-Man: Beyond the Spider-Verse",
        "genre": "Action, Animation",
        "language": "English",
        "duration": "2h 26m",
        "rating": 9.2,
        "certification": "UA",
        "formats": "IMAX 3D, Dolby Atmos",
        "industry": "Marvel",
        "description": "Miles Morales races across vibrant dimensions with Gwen Stacy and allies to save his father and shatter canon destiny.",
        "cast_crew": "Directed by Joaquim Dos Santos • Marvel • Starring Shameik Moore, Hailee Steinfeld, Oscar Isaac",
        "trailer_url": "https://www.youtube.com/watch?v=cqGjhVJWtEg",
        "poster_url": "/static/images/posters/poster_spiderman.svg",
        "release_date": "2026-12-04",
        "status": "now_showing",
        "is_trending": True,
        "is_recommended": True,
    },
    {
        "movie_id": "mov_kalki_14",
        "title": "Kalki 2898 AD",
        "genre": "Sci-Fi, Action",
        "language": "Telugu",
        "duration": "3h 01m",
        "rating": 9.0,
        "certification": "UA 13+",
        "formats": "IMAX 3D, Dolby Atmos",
        "industry": "Indian",
        "description": "In a dystopian future city of Kasi, a bounty hunter collides with an ancient prophecy that could reshape humanity.",
        "cast_crew": "Directed by Nag Ashwin • Starring Prabhas, Amitabh Bachchan, Deepika Padukone, Kamal Haasan",
        "trailer_url": "https://www.youtube.com/watch?v=kQDd1AhGIHk",
        "poster_url": "/static/images/posters/poster_14.jpg",
        "release_date": "2026-11-29",
        "status": "now_showing",
        "is_trending": True,
        "is_recommended": True,
    },
    {
        "movie_id": "mov_deadpool_04",
        "title": "Deadpool & Wolverine",
        "genre": "Action, Comedy",
        "language": "English",
        "duration": "2h 08m",
        "rating": 8.9,
        "certification": "A",
        "formats": "4DX, IMAX, Dolby Atmos",
        "industry": "Marvel",
        "description": "Wade Wilson teams up with a reluctant Wolverine from another universe in a chaotic Marvel Studios multiverse mission.",
        "cast_crew": "Directed by Shawn Levy • Marvel Studios • Starring Ryan Reynolds, Hugh Jackman",
        "trailer_url": "https://www.youtube.com/watch?v=73_1biulkYk",
        "poster_url": "/static/images/posters/poster_deadpool.svg",
        "release_date": "2026-11-26",
        "status": "now_showing",
        "is_trending": False,
        "is_recommended": True,
    },
    {
        "movie_id": "mov_rrr_15",
        "title": "RRR: Rise Roar Revolt",
        "genre": "Action, Drama",
        "language": "Telugu",
        "duration": "3h 07m",
        "rating": 9.3,
        "certification": "UA",
        "formats": "IMAX, Dolby Atmos",
        "industry": "Indian",
        "description": "A fearless revolutionary and a conflicted British-era officer forge an unforgettable bond of friendship before destiny tests them.",
        "cast_crew": "Directed by S. S. Rajamouli • Starring N. T. Rama Rao Jr., Ram Charan, Alia Bhatt",
        "trailer_url": "https://www.youtube.com/watch?v=f_vbAtFSEc0",
        "poster_url": "/static/images/posters/poster_15.jpg",
        "release_date": "2026-11-18",
        "status": "now_showing",
        "is_trending": True,
        "is_recommended": True,
    },
    {
        "movie_id": "mov_jawan_16",
        "title": "Jawan",
        "genre": "Action, Thriller",
        "language": "Hindi",
        "duration": "2h 49m",
        "rating": 8.6,
        "certification": "UA",
        "formats": "IMAX, 4DX, 2D",
        "industry": "Indian",
        "description": "A man driven by a personal vendetta sets out to rectify societal wrongs while keeping a promise made years ago.",
        "cast_crew": "Directed by Atlee • Starring Shah Rukh Khan, Nayanthara, Vijay Sethupathi",
        "trailer_url": "https://www.youtube.com/watch?v=COv52Qyctws",
        "poster_url": "/static/images/posters/poster_16.svg",
        "release_date": "2026-11-25",
        "status": "now_showing",
        "is_trending": True,
        "is_recommended": False,
    },
    {
        "movie_id": "mov_interstellar_05",
        "title": "Interstellar: IMAX Legacy",
        "genre": "Sci-Fi, Drama",
        "language": "English",
        "duration": "2h 49m",
        "rating": 9.5,
        "certification": "UA",
        "formats": "IMAX 70mm, Laser IMAX",
        "industry": "Hollywood",
        "description": "A team of explorers travel through a wormhole in space in an attempt to ensure humanity's survival.",
        "cast_crew": "Directed by Christopher Nolan • Starring Matthew McConaughey, Anne Hathaway, Jessica Chastain",
        "trailer_url": "https://www.youtube.com/watch?v=zSWdZVtXT7E",
        "poster_url": "/static/images/posters/poster_interstellar.svg",
        "release_date": "2026-12-01",
        "status": "now_showing",
        "is_trending": False,
        "is_recommended": True,
    },
    {
        "movie_id": "mov_kantara_17",
        "title": "Kantara",
        "genre": "Action, Mystery",
        "language": "Kannada",
        "duration": "2h 28m",
        "rating": 9.1,
        "certification": "UA",
        "formats": "Dolby Atmos, 2D",
        "industry": "Indian",
        "description": "Set in a coastal forest village, a fiery local youth clashes with an upright forest officer amidst ancient folklore.",
        "cast_crew": "Directed by Rishab Shetty • Starring Rishab Shetty, Sapthami Gowda, Kishore",
        "trailer_url": "https://www.youtube.com/watch?v=8mrVmf239GU",
        "poster_url": "/static/images/posters/poster_17.svg",
        "release_date": "2026-12-01",
        "status": "now_showing",
        "is_trending": False,
        "is_recommended": True,
    },
    {
        "movie_id": "mov_vikram_18",
        "title": "Vikram",
        "genre": "Action, Thriller",
        "language": "Tamil",
        "duration": "2h 55m",
        "rating": 8.9,
        "certification": "UA",
        "formats": "Dolby Atmos, 2D",
        "industry": "Indian",
        "description": "A special investigator uncovers a masked vigilante group and an underworld narcotics cartel during a relentless manhunt.",
        "cast_crew": "Directed by Lokesh Kanagaraj • Starring Kamal Haasan, Vijay Sethupathi, Fahadh Faasil",
        "trailer_url": "https://www.youtube.com/watch?v=OKBMCL-frPU",
        "poster_url": "/static/images/posters/poster_18.svg",
        "release_date": "2026-12-03",
        "status": "now_showing",
        "is_trending": False,
        "is_recommended": True,
    },
    {
        "movie_id": "mov_stree2_19",
        "title": "Stree 2",
        "genre": "Comedy, Horror",
        "language": "Hindi",
        "duration": "2h 27m",
        "rating": 8.5,
        "certification": "UA",
        "formats": "Dolby Atmos, 2D",
        "industry": "Indian",
        "description": "The town of Chanderi faces a terrifying headless phantom, forcing Vicky and his friends back into a hilarious supernatural mission.",
        "cast_crew": "Directed by Amar Kaushik • Starring Rajkummar Rao, Shraddha Kapoor, Pankaj Tripathi",
        "trailer_url": "https://www.youtube.com/watch?v=KVnheXywIbY",
        "poster_url": "/static/images/posters/poster_19.svg",
        "release_date": "2026-12-07",
        "status": "now_showing",
        "is_trending": False,
        "is_recommended": True,
    },
    {
        "movie_id": "mov_manjummel_20",
        "title": "Manjummel Boys",
        "genre": "Adventure, Drama",
        "language": "Malayalam",
        "duration": "2h 15m",
        "rating": 9.0,
        "certification": "U",
        "formats": "Dolby Atmos, 2D",
        "industry": "Indian",
        "description": "A group of friends on a trip to Kodaikanal must unite in a breathtaking rescue mission when one of them falls into the Guna Caves.",
        "cast_crew": "Directed by Chidambaram • Starring Soubin Shahir, Sreenath Bhasi, Balu Varghese",
        "trailer_url": "https://www.youtube.com/watch?v=id848Ww1YLo",
        "poster_url": "/static/images/posters/poster_20.svg",
        "release_date": "2026-12-09",
        "status": "now_showing",
        "is_trending": False,
        "is_recommended": True,
    },
    {
        "movie_id": "mov_dune_06",
        "title": "Dune: Messiah",
        "genre": "Sci-Fi, Adventure",
        "language": "English",
        "duration": "2h 48m",
        "rating": 9.1,
        "certification": "UA 13+",
        "formats": "IMAX, Dolby Atmos",
        "industry": "Hollywood",
        "description": "Twelve years after ascending as Emperor of the Known Universe, Paul Atreides faces political conspiracies on Arrakis.",
        "cast_crew": "Directed by Denis Villeneuve • Starring Timothée Chalamet, Zendaya, Florence Pugh",
        "trailer_url": "https://www.youtube.com/watch?v=Way9Dexny3w",
        "poster_url": "/static/images/posters/poster_dune.svg",
        "release_date": "2027-01-18",
        "status": "coming_soon",
        "is_trending": False,
        "is_recommended": False,
    },
]

SAMPLE_CINEMAS = [
    {
        "cinema_id": "cin_hyd_amb",
        "cinema_name": "AMB Cinemas Gachibowli",
        "city": "Hyderabad",
        "address": "Sarath City Capital Mall, Kondapur, Hyderabad",
        "amenities": "Laser Projection, Dolby Atmos, VIP Recliners",
        "poster_url": "/static/images/cinemas/cinema_01.svg",
    },
    {
        "cinema_id": "cin_hyd_pvr",
        "cinema_name": "PVR ICON Madhapur",
        "city": "Hyderabad",
        "address": "Next Galleria Mall, Hitec City, Hyderabad",
        "amenities": "4DX, Dolby Atmos, Gourmet Lounge",
        "poster_url": "/static/images/cinemas/cinema_02.svg",
    },
    {
        "cinema_id": "cin_mum_inox",
        "cinema_name": "INOX Megaplex Malad",
        "city": "Mumbai",
        "address": "Inorbit Mall, Malad West, Mumbai",
        "amenities": "IMAX Laser, INSIGNIA, Dolby Atmos",
        "poster_url": "/static/images/cinemas/cinema_03.svg",
    },
    {
        "cinema_id": "cin_blr_orion",
        "cinema_name": "PVR Orion Mall Rajajinagar",
        "city": "Bengaluru",
        "address": "Brigade Gateway, Malleswaram, Bengaluru",
        "amenities": "IMAX, Gold Class, 4K Laser",
        "poster_url": "/static/images/cinemas/cinema_04.svg",
    },
    {
        "cinema_id": "cin_chn_sat",
        "cinema_name": "PVR Sathyam Royapettah",
        "city": "Chennai",
        "address": "8 Thiru Vi Ka Road, Royapettah, Chennai",
        "amenities": "Dolby Atmos, 4K RGB Laser",
        "poster_url": "/static/images/cinemas/cinema_05.svg",
    },
    {
        "cinema_id": "cin_del_cut",
        "cinema_name": "PVR Director's Cut Ambience",
        "city": "Delhi NCR",
        "address": "Ambience Mall, Vasant Kunj, New Delhi",
        "amenities": "Luxury Recliners, Fine Dining, Atmos",
        "poster_url": "/static/images/cinemas/cinema_06.svg",
    },
]


def seed_database(db: BaseDatabaseAdapter) -> None:
    now_iso = utc_now_iso()

    # 1. Seed Demo Admin & Demo User
    admin_email = os.getenv("ADMIN_DEFAULT_EMAIL", "admin@moviemagic.demo")
    admin_pw = os.getenv("ADMIN_DEFAULT_PASSWORD", "AdminMagic@2026")
    user_email = os.getenv("DEMO_USER_EMAIL", "alex@moviemagic.demo")
    user_pw = os.getenv("DEMO_USER_PASSWORD", "MovieUser@2026")

    for uid, name, email, phone, pw, role in [
        ("usr_admin_01", "Movie Magic Admin", admin_email, "+1 800 555 0100", admin_pw, "admin"),
        ("usr_demo_01", "Alex Mercer", user_email, "+1 800 555 0142", user_pw, "user"),
    ]:
        if not db.get_user_by_email(email):
            try:
                db.create_user(
                    {
                        "user_id": uid,
                        "name": name,
                        "email": email,
                        "phone": phone,
                        "password_hash": generate_password_hash(pw),
                        "role": role,
                        "created_at": now_iso,
                    }
                )
            except DuplicateEmailError:
                pass

    # 2. Seed Movies
    for movie in SAMPLE_MOVIES:
        if not db.get_movie(movie["movie_id"]):
            rec = dict(movie)
            rec["created_at"] = now_iso
            db.create_movie(rec)

    # 3. Seed Cinemas
    for cinema in SAMPLE_CINEMAS:
        if not db.get_cinema(cinema["cinema_id"]):
            rec = dict(cinema)
            rec["created_at"] = now_iso
            db.create_cinema(rec)

    # 4. Seed Upcoming Shows (today, +1 day, +2 days) if no shows exist yet
    if not db.list_all_shows():
        today = datetime.now(timezone.utc).date()
        show_times = ["11:30 AM", "03:15 PM", "07:00 PM", "10:15 PM"]
        now_showing_movies = [m for m in SAMPLE_MOVIES if m["status"] == "now_showing"]

        show_idx = 1
        for day_offset in (0, 1, 2):
            show_date = (today + timedelta(days=day_offset)).strftime("%Y-%m-%d")
            for m_idx, movie in enumerate(now_showing_movies):
                # Assign 2 cinemas per movie per day for rich multi-city coverage
                c1 = SAMPLE_CINEMAS[(m_idx + day_offset) % len(SAMPLE_CINEMAS)]
                c2 = SAMPLE_CINEMAS[(m_idx + day_offset + 2) % len(SAMPLE_CINEMAS)]
                for t_idx, cinema in enumerate((c1, c2)):
                    show_id = f"shw_seed_{show_idx:03d}"
                    show_idx += 1
                    sample_booked = ["D5", "D6"] if show_idx % 3 == 0 else []
                    db.create_show(
                        {
                            "show_id": show_id,
                            "movie_id": movie["movie_id"],
                            "cinema_id": cinema["cinema_id"],
                            "show_date": show_date,
                            "show_time": show_times[(m_idx + t_idx + day_offset) % len(show_times)],
                            "screen_name": f"Audi {(t_idx % 3) + 1} - Dolby Atmos",
                            "seat_capacity": TOTAL_THEATER_SEATS,
                            "available_seats": TOTAL_THEATER_SEATS - len(sample_booked),
                            "booked_seats": sample_booked,
                            "blocked_seats": [],
                            "seat_version": 1,
                            "pricing": {"Silver": 180.0, "Gold": 280.0, "Platinum": 450.0},
                            "created_at": now_iso,
                        }
                    )


if __name__ == "__main__":
    adapter = create_database_adapter(
        {
            "DB_BACKEND": Config.DB_BACKEND,
            "LOCAL_DB_PATH": Config.LOCAL_DB_PATH,
            "AWS_REGION": Config.AWS_REGION,
            "DYNAMODB_TABLE_PREFIX": Config.DYNAMODB_TABLE_PREFIX,
            "DYNAMODB_ENDPOINT_URL": Config.DYNAMODB_ENDPOINT_URL,
        }
    )
    seed_database(adapter)
    print(f"Seeded Movie Magic database successfully using backend '{adapter.backend_name}'.")
