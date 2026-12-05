import os
import ssl
import pg8000.dbapi


def get_connection():
    ssl_context = ssl.create_default_context(
        cafile=os.path.join(
            os.path.dirname(__file__),
            "global-bundle.pem"
        )
    )

    return pg8000.dbapi.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", "5432")),
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        ssl_context=ssl_context,
        timeout=5
    )


def lambda_handler(event, context):
    conn = get_connection()
    cursor = conn.cursor()

    opened_capsules = []

    try:
        cursor.execute("""
            UPDATE capsules c
            SET opened_at = NOW() AT TIME ZONE 'UTC'
            FROM users u
            WHERE u.id = c.user_id
              AND c.opened_at IS NULL
              AND c.open_at <= NOW() AT TIME ZONE 'UTC'
            RETURNING
                c.id,
                c.user_id,
                c.title,
                COALESCE(c.recipient_email, u.email)
        """)

        rows = cursor.fetchall()

        for capsule_id, user_id, title, recipient in rows:

            event_id = f"capsule.opened:{capsule_id}"

            message = f'Your capsule "{title}" is now open.'

            cursor.execute("""
                INSERT INTO notifications (
                    capsule_id,
                    user_id,
                    recipient,
                    message,
                    event_id
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (event_id) DO NOTHING
            """, (
                capsule_id,
                user_id,
                recipient,
                message,
                event_id
            ))

            opened_capsules.append({
                "capsule_id": capsule_id,
                "event_id": event_id
            })

        conn.commit()

        for capsule in opened_capsules:
            print(f"Capsule opened: {capsule['event_id']}")

        print(f"Opened capsules: {len(opened_capsules)}")

        return {
            "type": "capsule.opened",
            "opened_count": len(opened_capsules),
            "opened_capsules": opened_capsules
        }

    except Exception as error:
        conn.rollback()
        print(f"Opening failed: {type(error).__name__}")
        raise

    finally:
        cursor.close()
        conn.close()