from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = 'users'
    __table_args__ = (
        UniqueConstraint('email_normalized', name='uq_users_email_normalized'),
        CheckConstraint('id > 0', name='ck_users_id_positive'),
        CheckConstraint('length(email_normalized) BETWEEN 1 AND 254', name='ck_users_email_length'),
        CheckConstraint('length(display_name) BETWEEN 1 AND 50', name='ck_users_display_name_length'),
        CheckConstraint('length(password_hash) > 0', name='ck_users_password_hash_nonempty'),
        CheckConstraint("typeof(auth_version) = 'integer' AND auth_version > 0", name='ck_users_auth_version'),
        {'sqlite_autoincrement': True},
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email_normalized: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    auth_version: Mapped[int] = mapped_column(Integer, server_default='1')
    created_at: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(Text)

    def public(self):
        return dict(id=self.id, display_name=self.display_name, email=self.email_normalized, created_at=self.created_at)


class Event(Base):
    __tablename__ = 'events'
    __table_args__ = (
        CheckConstraint('id > 0', name='ck_events_id_positive'),
        CheckConstraint("typeof(user_id) = 'integer' AND user_id > 0", name='ck_events_user_id'),
        CheckConstraint('length(title) BETWEEN 1 AND 120', name='ck_events_title_length'),
        CheckConstraint('length(description) <= 4000', name='ck_events_description_length'),
        CheckConstraint('length(location) <= 255', name='ck_events_location_length'),
        CheckConstraint("color IN ('blue','purple','pink','green','orange')", name='ck_events_color'),
        CheckConstraint("typeof(all_day) = 'integer' AND all_day IN (0,1)", name='ck_events_all_day'),
        CheckConstraint("typeof(version) = 'integer' AND version > 0", name='ck_events_version'),
        CheckConstraint('''(all_day = 0 AND start_at IS NOT NULL AND end_at IS NOT NULL
            AND start_date IS NULL AND end_date IS NULL AND end_at > start_at)
            OR (all_day = 1 AND start_at IS NULL AND end_at IS NULL
            AND start_date IS NOT NULL AND end_date IS NOT NULL AND end_date > start_date)''', name='ck_events_time_mode'),
        Index('ix_events_user_start_at_id', 'user_id', 'start_at', 'id'),
        Index('ix_events_user_end_at', 'user_id', 'end_at'),
        Index('ix_events_user_start_date_id', 'user_id', 'start_date', 'id'),
        Index('ix_events_user_end_date', 'user_id', 'end_date'),
        {'sqlite_autoincrement': True},
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', name='fk_events_user_id_users', ondelete='RESTRICT', onupdate='RESTRICT'))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default='')
    location: Mapped[str] = mapped_column(Text, server_default='')
    color: Mapped[str] = mapped_column(Text, server_default='blue')
    all_day: Mapped[int] = mapped_column(Integer)
    start_at: Mapped[str | None] = mapped_column(Text)
    end_at: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[str | None] = mapped_column(Text)
    end_date: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, server_default='1')
    created_at: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(Text)

    def public(self):
        result = {c.name: getattr(self, c.name) for c in self.__table__.columns if c.name != 'user_id'}
        result['all_day'] = bool(result['all_day'])
        return result


# Match the canonical SQL shapes in docs/2.資料結構圖.md.
for model in (User, Event):
    for column in ('created_at', 'updated_at'):
        model.__table__.append_constraint(CheckConstraint(
            f"length({column}) = 27 AND {column} GLOB '????-??-??T??:??:??.??????Z'",
            name=f'ck_{model.__tablename__}_{column}_shape'))
for column in ('start_at', 'end_at', 'start_date', 'end_date'):
    shape = '????-??-??T??:??:??.??????Z' if column.endswith('_at') else '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
    length = 27 if column.endswith('_at') else 10
    Event.__table__.append_constraint(CheckConstraint(
        f"{column} IS NULL OR (length({column}) = {length} AND {column} GLOB '{shape}')",
        name=f'ck_events_{column}_shape'))
