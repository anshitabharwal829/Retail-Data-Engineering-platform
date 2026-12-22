from datetime import UTC, datetime
from typing import Annotated

from pydantic import PlainSerializer

# The database stores naive UTC. Send it with a "Z" so browsers know it is UTC.
UTCDateTime = Annotated[
    datetime,
    PlainSerializer(lambda value: value.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z"), return_type=str),
]
