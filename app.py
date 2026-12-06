from flask import Flask, render_template_string, request, url_for
import getpass
import psycopg
from psycopg.rows import dict_row

app = Flask(__name__)

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "theater_booking_db",
    "user": "postgres",
    "password": "",
}


def get_connection():
    return psycopg.connect(**DB_CONFIG, row_factory=dict_row)


def error_page(message, status=400):
    return render_template_string(
        """
        <!doctype html>
        <html lang="ko">
        <head>
            <meta charset="utf-8">
            <title>안내</title>
        </head>
        <body>
            <h1>{{ message }}</h1>
            <p><a href="{{ url_for('home') }}">공연 목록으로 돌아가기</a></p>
        </body>
        </html>
        """,
        message=message,
    ), status


@app.route("/")
def home():
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        p.performance_id,
                        w.title,
                        p.starts_at,
                        v.venue_name
                    FROM performance p
                    JOIN work w ON w.work_id = p.work_id
                    JOIN venue v ON v.venue_id = p.venue_id
                    WHERE p.starts_at > CURRENT_TIMESTAMP
                    ORDER BY p.starts_at
                    """
                )
                performances = cursor.fetchall()
    except psycopg.Error:
        app.logger.exception("공연 목록 조회 오류")
        return error_page("데이터베이스 연결 또는 공연 조회에 문제가 생겼어.", 500)

    return render_template_string(
        """
        <!doctype html>
        <html lang="ko">
        <head>
            <meta charset="utf-8">
            <title>극장 공연 예매 서비스</title>
            <style>
                body { font-family: sans-serif; max-width: 800px; margin: 40px auto; }
                li { margin: 16px 0; }
            </style>
        </head>
        <body>
            <h1>극장 공연 예매 서비스</h1>
            <h2>예매 가능한 공연 회차</h2>

            {% if performances %}
                <ul>
                {% for p in performances %}
                    <li>
                        <strong>{{ p.title }}</strong> —
                        {{ p.starts_at.strftime("%Y-%m-%d %H:%M") }}
                        ({{ p.venue_name }})
                        <a href="{{ url_for('performance_page',
                                             performance_id=p.performance_id) }}">
                            좌석 보기
                        </a>
                    </li>
                {% endfor %}
                </ul>
            {% else %}
                <p>예매 가능한 공연 회차가 없어.</p>
            {% endif %}

            <p>시연용 화면이며 실제 결제는 이루어지지 않아.</p>
        </body>
        </html>
        """,
        performances=performances,
    )


@app.route("/performance/<int:performance_id>")
def performance_page(performance_id):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        p.performance_id,
                        p.venue_id,
                        p.starts_at,
                        w.title,
                        v.venue_name
                    FROM performance p
                    JOIN work w ON w.work_id = p.work_id
                    JOIN venue v ON v.venue_id = p.venue_id
                    WHERE p.performance_id = %s
                      AND p.starts_at > CURRENT_TIMESTAMP
                    """,
                    (performance_id,),
                )
                performance = cursor.fetchone()

                if performance is None:
                    return error_page("해당하는 예매 가능 회차를 찾지 못했어.", 404)

                cursor.execute(
                    """
                    SELECT
                        s.seat_id,
                        s.section_name,
                        s.row_label,
                        s.seat_number,
                        s.grade,
                        tt.price,
                        EXISTS (
                            SELECT 1
                            FROM ticket t
                            JOIN reservation r
                              ON r.reservation_id = t.reservation_id
                            WHERE r.performance_id = %s
                              AND t.seat_id = s.seat_id
                              AND t.ticket_status <> 'CANCELED'
                        ) AS is_booked
                    FROM seat s
                    JOIN ticket_type tt
                      ON tt.performance_id = %s
                     AND tt.section_name = s.section_name
                     AND tt.seat_grade = s.grade
                    WHERE s.venue_id = %s
                    ORDER BY s.section_name, s.row_label, s.seat_number
                    """,
                    (
                        performance_id,
                        performance_id,
                        performance["venue_id"],
                    ),
                )
                seats = cursor.fetchall()

    except psycopg.Error:
        app.logger.exception("좌석 조회 오류")
        return error_page("좌석을 불러오지 못했어. VS Code 터미널의 오류를 확인해줘.", 500)

    return render_template_string(
        """
        <!doctype html>
        <html lang="ko">
        <head>
            <meta charset="utf-8">
            <title>좌석 선택</title>
            <style>
                body { font-family: sans-serif; max-width: 800px; margin: 40px auto; }
                .seat { display: block; margin: 12px 0; }
            </style>
        </head>
        <body>
            <p><a href="{{ url_for('home') }}">공연 목록</a></p>
            <h1>{{ performance.title }}</h1>
            <p>
                {{ performance.starts_at.strftime("%Y-%m-%d %H:%M") }}
                · {{ performance.venue_name }}
            </p>
            <p>A구역은 왼쪽, B구역은 가운데, C구역은 오른쪽이야.</p>
            <p>좌석은 한 번에 최대 10개까지 선택할 수 있어.</p>

            {% if seats %}
                <form action="{{ url_for('book') }}" method="post">
                    <input type="hidden" name="performance_id"
                           value="{{ performance.performance_id }}">

                    {% for seat in seats %}
                        <label class="seat">
                            <input type="checkbox" name="seat_ids"
                                   value="{{ seat.seat_id }}"
                                   {% if seat.is_booked %}disabled{% endif %}>
                            {{ seat.section_name }}구역
                            {{ seat.row_label }}열 {{ seat.seat_number }}번
                            ({{ seat.grade }}, {{ seat.price }}원)
                            {% if seat.is_booked %}
                                — 예약됨
                            {% else %}
                                — 선택 가능
                            {% endif %}
                        </label>
                    {% endfor %}

                    <button type="submit">선택한 좌석 예매하기</button>
                </form>
            {% else %}
                <p>이 회차에 표시할 좌석이나 가격 정보가 없어.</p>
            {% endif %}

            <script>
                const form = document.querySelector("form");
                if (form) {
                    form.addEventListener("submit", function(event) {
                        const count = document.querySelectorAll(
                            'input[name="seat_ids"]:checked'
                        ).length;

                        if (count < 1 || count > 10) {
                            event.preventDefault();
                            alert("좌석을 1개 이상, 최대 10개까지 선택해줘.");
                        }
                    });
                }
            </script>
        </body>
        </html>
        """,
        performance=performance,
        seats=seats,
    )


@app.route("/book", methods=["POST"])
def book():
    try:
        performance_id = int(request.form.get("performance_id", "0"))
        selected_seat_ids = [
            int(value) for value in request.form.getlist("seat_ids")
        ]
    except ValueError:
        return error_page("공연 회차나 좌석 정보가 올바르지 않아.")

    if not 1 <= len(selected_seat_ids) <= 10:
        return error_page("좌석은 1개 이상, 최대 10개까지 선택할 수 있어.")

    if len(selected_seat_ids) != len(set(selected_seat_ids)):
        return error_page("같은 좌석이 중복 선택되었어.")

    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT venue_id
                    FROM performance
                    WHERE performance_id = %s
                      AND starts_at > CURRENT_TIMESTAMP
                    """,
                    (performance_id,),
                )
                performance = cursor.fetchone()

                if performance is None:
                    return error_page("예매 가능한 공연 회차를 찾지 못했어.")

                cursor.execute(
                    """
                    SELECT account_id
                    FROM account
                    WHERE role = 'AUDIENCE'
                    ORDER BY account_id
                    LIMIT 1
                    """
                )
                audience = cursor.fetchone()

                if audience is None:
                    return error_page(
                        "예매할 관객 계정이 없어. ACCOUNT에 AUDIENCE 계정이 필요해.",
                        500,
                    )

                cursor.execute(
                    """
                    SELECT
                        s.seat_id,
                        tt.ticket_type_id,
                        tt.price
                    FROM seat s
                    JOIN ticket_type tt
                      ON tt.performance_id = %s
                     AND tt.section_name = s.section_name
                     AND tt.seat_grade = s.grade
                    WHERE s.venue_id = %s
                      AND s.seat_id = ANY(%s)
                      AND NOT EXISTS (
                          SELECT 1
                          FROM ticket t
                          JOIN reservation r
                            ON r.reservation_id = t.reservation_id
                          WHERE r.performance_id = %s
                            AND t.seat_id = s.seat_id
                            AND t.ticket_status <> 'CANCELED'
                      )
                    ORDER BY s.seat_id
                    FOR UPDATE OF s
                    """,
                    (
                        performance_id,
                        performance["venue_id"],
                        selected_seat_ids,
                        performance_id,
                    ),
                )
                available_seats = cursor.fetchall()

                if len(available_seats) != len(selected_seat_ids):
                    return error_page(
                        "선택한 좌석 중 이미 예약된 좌석이 있어. 좌석을 다시 확인해줘."
                    )

                cursor.execute(
                    """
                    INSERT INTO reservation
                        (audience_account_id, performance_id)
                    VALUES (%s, %s)
                    RETURNING reservation_id
                    """,
                    (audience["account_id"], performance_id),
                )
                reservation_id = cursor.fetchone()["reservation_id"]

                total_amount = 0

                for seat in available_seats:
                    price = seat["price"]
                    total_amount += price

                    cursor.execute(
                        """
                        INSERT INTO ticket
                            (reservation_id, seat_id, ticket_type_id,
                             price_at_booking, ticket_status, payment_status)
                        VALUES (%s, %s, %s, %s, 'BOOKED', 'PAID')
                        RETURNING ticket_id
                        """,
                        (
                            reservation_id,
                            seat["seat_id"],
                            seat["ticket_type_id"],
                            price,
                        ),
                    )
                    ticket_id = cursor.fetchone()["ticket_id"]

                    cursor.execute(
                        """
                        INSERT INTO payment_history
                            (ticket_id, history_type, amount)
                        VALUES (%s, 'PAYMENT', %s)
                        """,
                        (ticket_id, price),
                    )

    except psycopg.Error:
        app.logger.exception("예매 처리 오류")
        return error_page(
            "예매 중 오류가 생겼어. VS Code 터미널에 나온 오류를 확인해줘.",
            500,
        )

    return render_template_string(
        """
        <!doctype html>
        <html lang="ko">
        <head>
            <meta charset="utf-8">
            <title>예매 완료</title>
        </head>
        <body>
            <h1>예매가 완료되었어</h1>
            <p>예약 번호: {{ reservation_id }}</p>
            <p>티켓 수: {{ ticket_count }}장</p>
            <p>시연용 결제 금액: {{ total_amount }}원</p>
            <p>실제 카드 결제는 이루어지지 않았어.</p>
            <p><a href="{{ url_for('home') }}">공연 목록으로 돌아가기</a></p>
        </body>
        </html>
        """,
        reservation_id=reservation_id,
        ticket_count=len(available_seats),
        total_amount=total_amount,
    )


if __name__ == "__main__":
    DB_CONFIG["password"] = getpass.getpass("PostgreSQL 비밀번호: ")
    app.run(host="127.0.0.1", port=5000, debug=False)