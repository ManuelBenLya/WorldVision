-- Regression: the literal "NA" (Namibia) must not become NULL when loading the seed.
select *
from {{ ref('dim_country') }}
where country_iso3 = 'NAM'
  and country_iso2 is distinct from 'NA'
