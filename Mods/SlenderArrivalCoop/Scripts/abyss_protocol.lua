local protocol = { maximumBytes = 1024 }

local function unsigned(value, maximum, digits)
    if not value or not value:match("^%d+$") or #value > digits then return end
    local number = tonumber(value)
    if number <= maximum then return number end
end

local function token(value, allowZero)
    return value and #value <= 24 and value:match("^%d+$") and (allowZero or tonumber(value) > 0)
end

function protocol.count(mask)
    local count = 0
    while mask > 0 do count, mask = count + (mask & 1), mask >> 1 end
    return count
end

function protocol.parse(packet)
    if type(packet) ~= "string" or #packet > protocol.maximumBytes or packet:sub(-1) ~= "\n"
        or packet:find("\r", 1, true) then return end
    local header, rows = packet:match("^([^\n]+)\n(.*)$")
    if not header then return end
    local fields = {}
    for field in (header .. "\t"):gmatch("([^\t]*)\t") do fields[#fields + 1] = field end
    local kind, request, round, serial, mask, phase, caught = table.unpack(fields)
    if not token(request) or not token(round, kind == "ABR1") then return end
    serial, mask = unsigned(serial, 999999999999, 12), unsigned(mask, 255, 3)
    phase, caught = unsigned(phase, 2, 1), unsigned(caught, 1, 1)
    if not serial or serial == 0 or not mask or not phase or not caught then return end
    local snapshot = { kind = kind, request = request, round = round, serial = serial,
        mask = mask, phase = phase, caught = caught == 1 }
    if kind == "ABR1" and #fields == 7 and rows == "" then return snapshot end
    if kind ~= "ABH1" or #fields ~= 9 then return end
    local count, goal = unsigned(fields[8], 8, 1), unsigned(fields[9], 8, 1)
    if not count or count == 0 or not goal or goal == 0 or goal > count or mask >= (1 << count) then return end
    if phase > 0 and (protocol.count(mask) < goal or caught == 1) then return end
    local layout = {}
    for row in rows:gmatch("([^\n]+)\n") do
        local values = {}
        for field in (row .. ","):gmatch("([^,]*),") do
            local number = tonumber(field)
            local limit = #values < 3 and 1e7 or 360
            if not number or not (math.abs(number) <= limit) then return end
            values[#values + 1] = number
        end
        if #values ~= 6 then return end
        layout[#layout + 1] = values
    end
    if #layout ~= count then return end
    -- Reject blank lines, missing line endings and unparsed trailing bytes.
    if select(2, rows:gsub("\n", "")) ~= count then return end
    snapshot.layout, snapshot.goal = layout, goal
    return snapshot
end

function protocol.request(request, round, serial, mask, lift, caught)
    local phase = type(lift) == "number" and lift or lift and 1 or 0
    return string.format("ABR1\t%s\t%s\t%d\t%d\t%d\t%d\n",
        request, round or "0", serial, mask, phase, caught and 1 or 0)
end

function protocol.snapshot(request, round, serial, mask, phase, caught, layout, goal)
    local rows = {}
    for i, transform in ipairs(layout) do
        rows[i] = string.format("%.3f,%.3f,%.3f,%.3f,%.3f,%.3f\n", table.unpack(transform))
    end
    return string.format("ABH1\t%s\t%s\t%d\t%d\t%d\t%d\t%d\t%d\n%s",
        request, round, serial, mask, phase, caught and 1 or 0, #layout, goal, table.concat(rows))
end

return protocol
