from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Response, status
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import Base, engine, get_db
from app.models import AlertEvent, DeviceNode
from app.schemas import (
    DeviceNodeCreate,
    DeviceNodeRead,
    DeviceNodeStatusUpdate,
    DeviceNodeWithAlerts,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield


app = FastAPI(title="NetPulse API", lifespan=lifespan)


@app.post("/nodes", response_model=DeviceNodeRead, status_code=status.HTTP_201_CREATED)
async def create_node(
    payload: DeviceNodeCreate, db: AsyncSession = Depends(get_db)
) -> DeviceNode:
    async with db.begin():
        node = DeviceNode(hostname=payload.hostname, ip_address=payload.ip_address)
        db.add(node)
        await db.flush()
        db.add(
            AlertEvent(
                device_id=node.id,
                severity="INFO",
                message="Onboarded",
            )
        )
    return node


@app.get("/nodes/{node_id}", response_model=DeviceNodeRead)
async def read_node(node_id: int, db: AsyncSession = Depends(get_db)) -> DeviceNode:
    node = await db.get(DeviceNode, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="Device node not found")
    return node


@app.get("/nodes/by-hostname/{hostname}", response_model=DeviceNodeRead)
async def read_node_by_hostname(
    hostname: str, db: AsyncSession = Depends(get_db)
) -> DeviceNode:
    result = await db.execute(
        select(DeviceNode).where(DeviceNode.hostname == hostname)
    )
    node = result.scalar_one_or_none()
    if node is None:
        raise HTTPException(status_code=404, detail="Device node not found")
    return node


@app.get("/nodes", response_model=list[DeviceNodeWithAlerts])
async def read_nodes(
    offset: int = 0,
    limit: int = 50,
    status_filter: str = "ACTIVE",
    db: AsyncSession = Depends(get_db),
) -> list[DeviceNode]:
    stmt = (
        select(DeviceNode)
        .options(selectinload(DeviceNode.alerts))
        .where(DeviceNode.status == status_filter)
        .order_by(DeviceNode.id.desc())
        .offset(offset)
        .limit(min(limit, 100))
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


@app.patch("/nodes/{node_id}/status", response_model=DeviceNodeRead)
async def update_node_status(
    node_id: int,
    payload: DeviceNodeStatusUpdate,
    db: AsyncSession = Depends(get_db),
) -> DeviceNode:
    async with db.begin():
        result = await db.execute(
            update(DeviceNode)
            .where(DeviceNode.id == node_id)
            .values(status=payload.status)
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Device node not found")
    return await db.get(DeviceNode, node_id)


@app.delete("/nodes/{node_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_node(node_id: int, db: AsyncSession = Depends(get_db)) -> Response:
    async with db.begin():
        result = await db.execute(delete(DeviceNode).where(DeviceNode.id == node_id))
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Device node not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)