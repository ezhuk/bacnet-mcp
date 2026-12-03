import json

import pytest
from bacpypes3.apdu import ErrorRejectAbortNack
from fastmcp import Client
from fastmcp.exceptions import ToolError
from pydantic import AnyUrl
from starlette.requests import Request


@pytest.mark.asyncio
async def test_read_object_list(server, mcp, client):
    """Test read_object_list tool."""
    result = await client.call_tool(
        "read_object_list",
        {"host": server.host, "port": server.port, "instance": 1000},
    )
    assert len(result.content) == 1
    assert "device" in result.content[0].text
    assert len(result.structured_content["result"]) == 5


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "prop,expected",
    [
        ("analogValue/1/presentValue", "5.0"),
        ("binaryValue/1/presentValue", "active"),
    ],
)
async def test_read_property(server, mcp, client, prop, expected):
    """Test read_property resource."""
    result = await client.read_resource(
        AnyUrl(f"udp://{server.host}:{server.port}/{prop}")
    )
    assert len(result) == 1
    assert result[0].text == expected


@pytest.mark.asyncio
async def test_read_property_multiple(server, mcp, client):
    """Test read_property_multiple tool."""
    result = await client.call_tool(
        "read_property_multiple",
        {
            "host": server.host,
            "port": server.port,
            "props": ["device,1000", ["objectName"]],
        },
    )
    assert len(result.content) == 1
    assert "device" in result.content[0].text


@pytest.mark.asyncio
async def test_write_property(server, mcp, client):
    """Test write_property tool."""
    result = await client.call_tool(
        "write_property",
        {
            "host": server.host,
            "port": server.port,
            "obj": "analogValue,1",
            "prop": "presentValue",
            "data": "11",
        },
    )
    assert len(result.content) == 1
    assert "succeeded" in result.content[0].text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "params",
    [
        {},
        {"low": 1000},
        {"low": 999, "high": 1001},
    ],
)
async def test_who_is(server, mcp, client, params):
    """Test who_is tool."""
    result = await client.call_tool("who_is", params)

    assert not result.is_error
    assert isinstance(result.structured_content["result"], list)


@pytest.mark.asyncio
async def test_who_is_error(server, mcp_error):
    """Test who_is tool error condition."""
    async with Client(mcp_error) as client:
        with pytest.raises(ToolError) as ex:
            result = await client.call_tool(
                "who_is",
                {
                    "low": 999,
                    "high": 1001,
                },
            )
            assert result.is_error
            assert "who_is_failed" in str(ex.value)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "params",
    [
        {"obj": "analogValue,1"},
        {"obj": "analogValue,1", "low": 1000},
        {"obj": "analogValue,1", "low": 999, "high": 1001},
    ],
)
async def test_who_has(server, mcp, client, params):
    """Test who_has tool."""
    result = await client.call_tool("who_has", params)

    assert not result.is_error
    assert isinstance(result.structured_content["result"], list)

    for response in result.structured_content["result"]:
        assert isinstance(response, dict)
        assert "deviceIdentifier" in response
        assert "objectIdentifier" in response
        assert "objectName" in response
        assert "pduSource" in response


@pytest.mark.asyncio
async def test_who_has_error(server, mcp_error):
    """Test who_has tool error condition."""
    async with Client(mcp_error) as client:
        with pytest.raises(ToolError) as ex:
            result = await client.call_tool(
                "who_has",
                {"low": 999, "high": 1001, "obj": "analogValue,1"},
            )
            assert result.is_error
            assert "who_has_failed" in str(ex.value)


@pytest.mark.asyncio
async def test_help_prompt(mcp, client):
    """Test help prompt."""
    result = await client.get_prompt("bacnet_help", {})
    assert len(result.messages) == 5


@pytest.mark.asyncio
async def test_error_prompt(mcp, client):
    """Test error prompt."""
    result = await client.get_prompt("bacnet_error", {"error": "Could not read data"})
    assert len(result.messages) == 2


@pytest.mark.asyncio
async def test_health_check(mcp):
    response = await mcp.health_check(
        Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/health",
                "headers": [],
            }
        )
    )
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_priority_array_and_relinquish(server, mcp, client):
    """A commanded value shows in priorityArray; a null write relinquishes it."""
    device = {"host": server.host, "port": server.port}
    await client.call_tool(
        "write_property",
        {
            **device,
            "obj": "analogValue,2",
            "prop": "presentValue",
            "data": "21.0",
            "priority": 8,
        },
    )
    result = await client.call_tool(
        "read_property",
        {**device, "obj": "analogValue", "instance": "2", "prop": "priorityArray"},
    )
    slots = json.loads(result.content[0].text)
    assert len(slots) == 16
    assert slots[7] == 21.0
    assert all(v is None for i, v in enumerate(slots) if i != 7)
    result = await client.call_tool(
        "read_property",
        {
            **device,
            "obj": "analogValue",
            "instance": "2",
            "prop": "currentCommandPriority",
        },
    )
    assert result.content[0].text == "8"

    await client.call_tool(
        "write_property",
        {
            **device,
            "obj": "analogValue,2",
            "prop": "presentValue",
            "data": None,
            "priority": 8,
        },
    )
    result = await client.call_tool(
        "read_property",
        {**device, "obj": "analogValue", "instance": "2", "prop": "priorityArray"},
    )
    assert json.loads(result.content[0].text) == [None] * 16
    result = await client.read_resource(
        AnyUrl(f"udp://{server.host}:{server.port}/analogValue/2/presentValue")
    )
    assert result[0].text == "18.0"


@pytest.mark.asyncio
async def test_error_reply_keeps_server_answering(server, mcp, client):
    """A device's error reply comes back as a tool error, and the next call still works."""
    device = {"host": server.host, "port": server.port}
    with pytest.raises(ToolError):
        await client.call_tool(
            "read_property",
            {**device, "obj": "analogValue", "instance": "99", "prop": "presentValue"},
        )
    result = await client.read_resource(
        AnyUrl(f"udp://{server.host}:{server.port}/analogValue/1/objectName")
    )
    assert result[0].text == "analog-value"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool,args",
    [
        ("read_object_list", {"instance": 9999}),
        ("read_property_multiple", {"props": ["analogValue,99", ["presentValue"]]}),
        (
            "write_property",
            {"obj": "analogValue,99", "prop": "presentValue", "data": "1.0"},
        ),
    ],
)
async def test_error_reply_from_each_tool(server, mcp, client, tool, args):
    """Each tool turns a device's error reply into a tool error."""
    with pytest.raises(ToolError):
        await client.call_tool(tool, {"host": server.host, "port": server.port, **args})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool,args",
    [
        ("who_is", {"low": 0, "high": 4194303}),
        ("who_has", {"low": 0, "high": 4194303, "obj": "analogValue,1"}),
    ],
)
async def test_error_reply_from_discovery(mcp, client, monkeypatch, tool, args):
    """Who-Is and Who-Has turn an error reply into a tool error."""

    class FailingApp:
        async def _fail(self, *a, **k):
            raise ErrorRejectAbortNack()

        who_is = who_has = _fail

    monkeypatch.setattr(mcp, "app", FailingApp())
    with pytest.raises(ToolError):
        await client.call_tool(tool, args)
