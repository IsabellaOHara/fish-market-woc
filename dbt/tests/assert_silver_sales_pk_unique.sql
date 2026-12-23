select order_id, fish_id, count(*) as row_count
from {{ ref('sales') }}
group by order_id, fish_id
having count(*) > 1
