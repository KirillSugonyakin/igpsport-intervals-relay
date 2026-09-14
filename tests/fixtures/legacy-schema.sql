create table if not exists sync_runs (
          id integer primary key autoincrement,
          mode text not null,
          status text not null,
          exit_code integer not null,
          ok integer,
          source text,
          listed integer,
          uploaded integer,
          skipped integer,
          failed integer,
          downloaded integer,
          recorded_at text not null
        );
create table if not exists workout_sync_state (
          intervals_event_id text primary key,
          igpsport_workout_id text,
          content_hash text,
          last_seen_at text not null,
          last_synced_at text,
          last_status text not null,
          last_error text
        );
create table if not exists intervals_workout_events (
          intervals_event_id text primary key,
          name text not null,
          activity_type text not null,
          start_date_local text,
          workout_doc_hash text,
          marker text not null,
          observed_status text not null,
          first_seen_at text not null,
          last_seen_at text not null,
          last_changed_at text not null
        );
create table if not exists workout_remote_state (
          intervals_event_id text primary key,
          igpsport_workout_id text,
          remote_status text not null,
          desired_action text not null,
          last_remote_seen_at text,
          last_upload_attempt_at text,
          last_upload_success_at text,
          last_error text
        );
