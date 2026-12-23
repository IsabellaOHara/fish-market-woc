with spine as (
    select cast(unnest(generate_series(date '2024-01-01', date '2025-12-31', interval 1 day)) as date) as date
),

calendar as (
    select
        cast(strftime(date, '%Y%m%d') as integer) as date_key,
        date,
        cast(isodow(date) as integer) as day_of_week,
        strftime(date, '%A') as day_name,
        isodow(date) in (6, 7) as is_weekend,
        cast(strftime(date, '%V') as integer) as iso_week,
        cast(strftime(date, '%G') as integer) as iso_year,
        strftime(date, '%G-W%V') as iso_year_week,
        cast(date_trunc('week', date) as date) as week_start_date,
        cast(extract(month from date) as integer) as month,
        strftime(date, '%B') as month_name,
        cast(extract(quarter from date) as integer) as quarter,
        cast(extract(year from date) as integer) as year
    from spine
)

select
    -1 as date_key,
    cast(null as date) as date,
    cast(null as integer) as day_of_week,
    'Unknown' as day_name,
    cast(null as boolean) as is_weekend,
    cast(null as integer) as iso_week,
    cast(null as integer) as iso_year,
    'Unknown' as iso_year_week,
    cast(null as date) as week_start_date,
    cast(null as integer) as month,
    'Unknown' as month_name,
    cast(null as integer) as quarter,
    cast(null as integer) as year

union all

select * from calendar
