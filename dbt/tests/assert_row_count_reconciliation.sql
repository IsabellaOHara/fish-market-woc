-- Fails if Bronze raw rows != exact duplicates removed + silver.sales + silver.sales_rejected,
-- or if gold.fact_sales drops/adds rows relative to silver.sales.
with raw_sales as (
    select count(*) as n
    from {{ source('bronze', 'fish_market_sales') }}
    where filename = (select max(filename) from {{ source('bronze', 'fish_market_sales') }})
),
deduped as (select count(*) as n from {{ ref('stg_sales_deduped') }}),
silver_ok as (select count(*) as n from {{ ref('sales') }}),
silver_rej as (select count(*) as n from {{ ref('sales_rejected') }}),
gold_sales as (select count(*) as n from {{ ref('fact_sales') }})

select
    raw_sales.n as raw_rows,
    raw_sales.n - deduped.n as dupes_removed,
    silver_ok.n as silver_rows,
    silver_rej.n as rejected_rows,
    gold_sales.n as gold_rows
from raw_sales, deduped, silver_ok, silver_rej, gold_sales
where raw_sales.n <> (raw_sales.n - deduped.n) + silver_ok.n + silver_rej.n
   or silver_ok.n <> gold_sales.n
