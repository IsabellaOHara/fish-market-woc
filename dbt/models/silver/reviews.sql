with raw_reviews as (
    select
        trim(review_id) as review_id,
        try_cast(posted_at as timestamp) as posted_at,
        cast(try_cast(posted_at as timestamp) as date) as posted_date,
        nullif(regexp_replace(trim(customer_name), '\s+', ' ', 'g'), '') as customer_name,
        nullif(lower(trim(customer_ref)), '') as customer_ref,
        nullif(lower(regexp_replace(trim(fish), '\s+', ' ', 'g')), '') as raw_fish_norm,
        cast(rating as integer) as rating,
        nullif(trim(title), '') as title,
        nullif(trim(text), '') as text,
        cast(likes as integer) as likes,
        photo is not null as has_photo,
        photo.file as photo_file,
        regexp_extract(filename, '[^/]+$') as _source_file,
        filename
    from {{ source('bronze', 'reviews') }}
    qualify row_number() over (partition by trim(review_id) order by filename desc) = 1
),

fish_ref as (
    select
        trim(fish_id) as fish_id,
        trim(name) as fish_name,
        lower(regexp_replace(trim(name), '\s+', ' ', 'g')) as fish_name_norm
    from {{ source('bronze', 'fish_catalogue') }}
    qualify filename = max(filename) over ()
),

aliases as (
    select
        lower(regexp_replace(trim(raw_fish_norm), '\s+', ' ', 'g')) as raw_fish_norm,
        trim(canonical_name) as canonical_name
    from {{ ref('fish_aliases') }}
)

select
    r.review_id,
    r.posted_at,
    r.posted_date,
    r.customer_name,
    r.customer_ref,
    fr.fish_id,
    fr.fish_name,
    r.rating,
    r.title,
    r.text,
    r.likes,
    r.has_photo,
    r.photo_file,
    r._source_file,
    current_timestamp as _silver_loaded_at
from raw_reviews r
left join aliases al
    on r.raw_fish_norm = al.raw_fish_norm
left join fish_ref fr
    on lower(coalesce(al.canonical_name, r.raw_fish_norm)) = fr.fish_name_norm
