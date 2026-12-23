select _bronze_row_hash, failed_rule_ids, quarantine_reason
from {{ ref('sales_rejected') }}
where len(failed_rule_ids) = 0
   or quarantine_reason is null
   or trim(quarantine_reason) = ''
