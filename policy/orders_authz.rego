package orders_authz

import rego.v1

default allow := false

default region := null

allow if {
    reason == "ALLOW_REGION"
}

region := input.principal.region if {
    allow
}

reason := "UNKNOWN_PRINCIPAL" if {
    not input.principal
} else := "UNKNOWN_PRINCIPAL" if {
    input.principal.principal_id != input.request.principal_id
} else := "ROLE_DENIED" if {
    input.principal.role != "agent"
} else := "ACTION_DENIED" if {
    input.request.action != "read"
} else := "RESOURCE_DENIED" if {
    input.request.resource != "orders_agent"
} else := "REGION_DENIED" if {
    not _region_ok
} else := "ALLOW_REGION"

_region_ok if {
    is_string(input.principal.region)
    input.principal.region != ""
    input.request.region == input.principal.region
}