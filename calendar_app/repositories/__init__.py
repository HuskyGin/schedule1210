from sqlalchemy import and_, delete, func, or_, select, update
from calendar_app.models import Event, User


class UserRepository:
    def __init__(self, db):
        self.db = db

    def by_email(self, email):
        return self.db.scalar(select(User).where(User.email_normalized == email))

    def by_id(self, user_id):
        return self.db.get(User, user_id)

    def add(self, values):
        user = User(**values)
        self.db.add(user)
        self.db.flush()
        return user


class EventRepository:
    def __init__(self, db):
        self.db = db

    def get(self, user_id, event_id):
        return self.db.scalar(select(Event).where(Event.user_id == user_id, Event.id == event_id))

    def add(self, values):
        event = Event(**values)
        self.db.add(event)
        self.db.flush()
        return event

    def update(self, user_id, event_id, version, values):
        return self.db.execute(update(Event).where(Event.id == event_id, Event.user_id == user_id,
            Event.version == version).values(**values), execution_options={'synchronize_session': False}).rowcount

    def delete(self, user_id, event_id, version):
        return self.db.execute(delete(Event).where(Event.id == event_id, Event.user_id == user_id,
            Event.version == version)).rowcount

    def list(self, user_id, start, end, start_utc, end_utc, query, page, per_page):
        filters = [Event.user_id == user_id, or_(
            and_(Event.all_day == 0, Event.start_at < end_utc, Event.end_at > start_utc),
            and_(Event.all_day == 1, Event.start_date < end, Event.end_date > start))]
        if query:
            filters.append(or_(Event.title.contains(query, autoescape=True), Event.location.contains(query, autoescape=True)))
        total = self.db.scalar(select(func.count()).select_from(Event).where(*filters))
        local_start = func.coalesce(Event.start_date + 'T00:00:00.000000',
            func.strftime('%Y-%m-%dT%H:%M:%S', func.substr(Event.start_at, 1, 19).concat('Z'), '+08:00')
            .concat(func.substr(Event.start_at, 20, 7)))
        events = self.db.scalars(select(Event).where(*filters).order_by(local_start, Event.id)
            .offset((page - 1) * per_page).limit(per_page)).all()
        return events, total
