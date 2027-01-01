--!strict
--[[
	zero-forge — VfxController.luau
	Sistema modular de VFX en 3 capas para Roblox:
	  1. Anticipación: carga/destello breve + PointLight + sfx_cast
	  2. Ejecución:    MeshPart VFX animado (TweenService) + Trail/Beam + ParticleEmitter Flipbook 4x4
	  3. Impacto:      "Juice" -> Hitstop (0.04-0.06s), flash Highlight + PointLight, CameraShake, sfx_impact

	Colocar en: ReplicatedStorage/ZeroForge/VfxController.luau
	Requiere:   ReplicatedStorage/ZeroForge/AssetRegistry.luau (generado por export_luau_registry.py)
	Opcional:   ReplicatedStorage/ZeroForge/VfxTemplates/<mesh_id> (MeshParts pre-importados de Studio)
]]

local Debris = game:GetService("Debris")
local RunService = game:GetService("RunService")
local SoundService = game:GetService("SoundService")
local TweenService = game:GetService("TweenService")

local AssetRegistry = require(script.Parent:WaitForChild("AssetRegistry"))

export type PlayOptions = {
	AccentColor: Color3?,
	AnticipationDuration: number?,
	ActiveDuration: number?,
	ImpactDuration: number?,
	HitstopDuration: number?,
	ShakeIntensity: number?,
	ScaleMultiplier: number?,
	EnableTrail: boolean?,
}

local VfxController = {}

local activeShakeToken = 0

local function getOrCreateContainer(): Folder
	local existing = workspace:FindFirstChild("_ZeroForgeVFX")
	if existing and existing:IsA("Folder") then
		return existing
	end
	local folder = Instance.new("Folder")
	folder.Name = "_ZeroForgeVFX"
	folder.Parent = workspace
	return folder
end

local function isValidAssetId(id: string?): boolean
	return id ~= nil and id ~= "" and string.match(id, "^rbxassetid://%d+$") ~= nil
end

local function playSound(soundId: string?, parent: Instance, volume: number, pitchJitter: number?)
	if not isValidAssetId(soundId) then
		return
	end
	local sound = Instance.new("Sound")
	sound.SoundId = soundId :: string
	sound.Volume = volume
	if pitchJitter and pitchJitter > 0 then
		sound.PlaybackSpeed = 1 + ((math.random() * 2 - 1) * pitchJitter)
	end
	sound.Parent = parent
	sound:Play()
	Debris:AddItem(sound, 6)
end

local function spawnVfxMesh(meshKey: string, startCFrame: CFrame, color: Color3, scaleStart: number, scaleEnd: number, duration: number, spinDeg: number): BasePart
	local container = getOrCreateContainer()
	local templatesFolder = script.Parent:FindFirstChild("VfxTemplates")
	local part: BasePart

	if templatesFolder then
		local template = templatesFolder:FindFirstChild(meshKey)
		if template and template:IsA("BasePart") then
			part = template:Clone()
		else
			local fallback = Instance.new("Part")
			fallback.Shape = Enum.PartType.Cylinder
			fallback.Size = Vector3.new(0.4, 3.0, 3.0)
			part = fallback
		end
	else
		local fallback = Instance.new("Part")
		fallback.Shape = Enum.PartType.Cylinder
		fallback.Size = Vector3.new(0.4, 3.0, 3.0)
		part = fallback
	end

	part.Name = "VFX_" .. meshKey
	part.Anchored = true
	part.CanCollide = false
	part.CanQuery = false
	part.CanTouch = false
	part.CastShadow = false
	part.Material = Enum.Material.Neon
	part.Color = color
	part.Transparency = 0.15

	local baseSize = part.Size
	part.Size = baseSize * scaleStart
	part.CFrame = startCFrame
	part.Parent = container

	local endCFrame = startCFrame * CFrame.Angles(0, math.rad(spinDeg), 0)
	local tweenInfo = TweenInfo.new(duration, Enum.EasingStyle.Quad, Enum.EasingDirection.Out)
	local tween = TweenService:Create(part, tweenInfo, {
		Size = baseSize * scaleEnd,
		CFrame = endCFrame,
		Transparency = 1,
	})
	tween:Play()
	Debris:AddItem(part, duration + 0.1)
	return part
end

local function spawnFlipbookBurst(textureId: string?, attachmentParent: BasePart, color: Color3, size: number, duration: number)
	if not isValidAssetId(textureId) then
		return
	end
	local attachment = Instance.new("Attachment")
	attachment.Parent = attachmentParent

	local emitter = Instance.new("ParticleEmitter")
	emitter.Texture = textureId :: string
	emitter.FlipbookLayout = Enum.ParticleFlipbookLayout.Grid4x4
	emitter.FlipbookMode = Enum.ParticleFlipbookMode.OneShot
	emitter.FlipbookStartRandom = false
	emitter.Color = ColorSequence.new(color, Color3.new(1, 1, 1))
	emitter.LightEmission = 1
	emitter.Rate = 0
	emitter.Lifetime = NumberRange.new(duration)
	emitter.Speed = NumberRange.new(0)
	emitter.Size = NumberSequence.new({
		NumberSequenceKeypoint.new(0, size * 0.7),
		NumberSequenceKeypoint.new(0.4, size),
		NumberSequenceKeypoint.new(1, size * 1.25),
	})
	emitter.Transparency = NumberSequence.new({
		NumberSequenceKeypoint.new(0, 0.0),
		NumberSequenceKeypoint.new(0.8, 0.25),
		NumberSequenceKeypoint.new(1, 1.0),
	})
	emitter.Parent = attachment
	emitter:Emit(1)
	Debris:AddItem(attachment, duration + 0.2)
end

local function attachShortTrail(part: BasePart, color: Color3, lifetime: number)
	local a0 = Instance.new("Attachment")
	a0.Position = Vector3.new(-part.Size.X * 0.35, 0, 0)
	a0.Parent = part

	local a1 = Instance.new("Attachment")
	a1.Position = Vector3.new(part.Size.X * 0.35, 0, 0)
	a1.Parent = part

	local trail = Instance.new("Trail")
	trail.Attachment0 = a0
	trail.Attachment1 = a1
	trail.Color = ColorSequence.new(color)
	trail.LightEmission = 1
	trail.Lifetime = lifetime
	trail.Transparency = NumberSequence.new(0.2, 1.0)
	trail.Parent = part
end

local function triggerCameraShake(intensity: number, duration: number)
	if not RunService:IsClient() or intensity <= 0 then
		return
	end
	local camera = workspace.CurrentCamera
	if not camera then
		return
	end

	activeShakeToken += 1
	local myToken = activeShakeToken
	local elapsed = 0
	local connection: RBXScriptConnection?

	connection = RunService.RenderStepped:Connect(function(dt)
		if myToken ~= activeShakeToken then
			if connection then
				connection:Disconnect()
			end
			return
		end
		elapsed += dt
		if elapsed >= duration then
			if connection then
				connection:Disconnect()
			end
			return
		end
		local decay = math.exp(-6 * (elapsed / duration))
		local offset = Vector3.new(
			(math.random() * 2 - 1) * intensity * decay,
			(math.random() * 2 - 1) * intensity * decay,
			0
		)
		camera.CFrame = camera.CFrame * CFrame.new(offset)
	end)
end

local function triggerHitstop(targetModel: Model?, duration: number)
	if not targetModel or duration <= 0 then
		return
	end
	local humanoid = targetModel:FindFirstChildOfClass("Humanoid")
	local animator = humanoid and humanoid:FindFirstChildOfClass("Animator")
	if not animator then
		return
	end
	local pausedTracks: { { Track: AnimationTrack, Speed: number } } = {}
	for _, track in ipairs(animator:GetPlayingAnimationTracks()) do
		table.insert(pausedTracks, { Track = track, Speed = track.Speed })
		track:AdjustSpeed(0)
	end
	task.delay(duration, function()
		for _, entry in ipairs(pausedTracks) do
			if entry.Track.IsPlaying then
				entry.Track:AdjustSpeed(entry.Speed)
			end
		end
	end)
end

local function flashTarget(targetModel: Model?, color: Color3, duration: number)
	if not targetModel then
		return
	end
	local highlight = Instance.new("Highlight")
	highlight.FillColor = color
	highlight.OutlineColor = Color3.new(1, 1, 1)
	highlight.FillTransparency = 0.25
	highlight.OutlineTransparency = 0
	highlight.Parent = targetModel

	local tween = TweenService:Create(
		highlight,
		TweenInfo.new(duration, Enum.EasingStyle.Quad, Enum.EasingDirection.Out),
		{ FillTransparency = 1, OutlineTransparency = 1 }
	)
	tween:Play()
	Debris:AddItem(highlight, duration + 0.05)
end

function VfxController.PlayAbility(
	abilityId: string,
	originCFrame: CFrame,
	targetModel: Model?,
	options: PlayOptions?
)
	local ability = AssetRegistry.Abilities[abilityId]
	if not ability then
		warn(string.format("[ZeroForge] Unknown ability id: %s", abilityId))
		return
	end

	local opts: PlayOptions = options or {}
	local color = opts.AccentColor or Color3.fromRGB(255, 200, 72)
	local anticipationDur = opts.AnticipationDuration or 0.14
	local activeDur = opts.ActiveDuration or 0.28
	local impactDur = opts.ImpactDuration or 0.35
	local hitstopDur = math.clamp(opts.HitstopDuration or 0.05, 0.0, 0.08)
	local shakeIntensity = opts.ShakeIntensity or 0.55
	local scaleMult = opts.ScaleMultiplier or 1.0

	local anchor = Instance.new("Part")
	anchor.Name = "_VfxAnchor_" .. abilityId
	anchor.Size = Vector3.new(0.2, 0.2, 0.2)
	anchor.Transparency = 1
	anchor.Anchored = true
	anchor.CanCollide = false
	anchor.CanQuery = false
	anchor.CFrame = originCFrame
	anchor.Parent = getOrCreateContainer()
	Debris:AddItem(anchor, anticipationDur + activeDur + impactDur + 1.0)

	-- CAPA 1: Anticipación (carga breve + destello + sfx_cast)
	playSound(ability.sfxCastEngineId, anchor.Parent and anchor or SoundService, 0.85, 0.06)
	local chargeLight = Instance.new("PointLight")
	chargeLight.Color = color
	chargeLight.Brightness = 0.5
	chargeLight.Range = 8 * scaleMult
	chargeLight.Parent = anchor

	TweenService:Create(
		chargeLight,
		TweenInfo.new(anticipationDur, Enum.EasingStyle.Quad, Enum.EasingDirection.Out),
		{ Brightness = 4.0, Range = 16 * scaleMult }
	):Play()

	if ability.anticipationVfxId and ability.anticipationVfxId ~= "" then
		local uiEntry = AssetRegistry.UI[ability.anticipationVfxId]
		if uiEntry and uiEntry.kind == "flipbook_4x4" then
			spawnFlipbookBurst(uiEntry.engineId, anchor, color, 4.5 * scaleMult, anticipationDur + 0.12)
		else
			spawnVfxMesh(ability.anticipationVfxId, originCFrame, color, 0.4 * scaleMult, 1.15 * scaleMult, anticipationDur, 60)
		end
	end

	-- CAPA 2: Ejecución (Mesh VFX animado + Trail + Flipbook 4x4)
	task.delay(anticipationDur, function()
		for _, vfxId in ipairs(ability.activeVfxIds) do
			local uiEntry = AssetRegistry.UI[vfxId]
			if uiEntry and uiEntry.kind == "flipbook_4x4" then
				spawnFlipbookBurst(uiEntry.engineId, anchor, color, 7.0 * scaleMult, activeDur + 0.15)
			else
				local meshPart = spawnVfxMesh(vfxId, originCFrame, color, 0.75 * scaleMult, 1.35 * scaleMult, activeDur, 145)
				if opts.EnableTrail ~= false then
					attachShortTrail(meshPart, color, math.min(activeDur, 0.2))
				end
			end
		end
	end)

	-- CAPA 3: Impacto / "Juice" (Hitstop + Highlight + PointLight flash + CameraShake + sfx_impact)
	task.delay(anticipationDur + activeDur * 0.45, function()
		local impactCFrame = originCFrame
		if targetModel and targetModel.PrimaryPart then
			impactCFrame = targetModel.PrimaryPart.CFrame
		end

		local impactAnchor = Instance.new("Part")
		impactAnchor.Size = Vector3.new(0.2, 0.2, 0.2)
		impactAnchor.Transparency = 1
		impactAnchor.Anchored = true
		impactAnchor.CanCollide = false
		impactAnchor.CanQuery = false
		impactAnchor.CFrame = impactCFrame
		impactAnchor.Parent = getOrCreateContainer()
		Debris:AddItem(impactAnchor, impactDur + 1.0)

		playSound(ability.sfxImpactEngineId, impactAnchor, 1.0, 0.08)

		local flashLight = Instance.new("PointLight")
		flashLight.Color = color
		flashLight.Brightness = 6.0
		flashLight.Range = 20 * scaleMult
		flashLight.Parent = impactAnchor
		TweenService:Create(
			flashLight,
			TweenInfo.new(impactDur, Enum.EasingStyle.Quad, Enum.EasingDirection.Out),
			{ Brightness = 0, Range = 6 * scaleMult }
		):Play()

		for _, impactId in ipairs(ability.impactVfxIds) do
			local uiEntry = AssetRegistry.UI[impactId]
			if uiEntry and uiEntry.kind == "flipbook_4x4" then
				spawnFlipbookBurst(uiEntry.engineId, impactAnchor, color, 8.0 * scaleMult, impactDur)
			else
				spawnVfxMesh(impactId, impactCFrame, color, 0.5 * scaleMult, 1.8 * scaleMult, impactDur, 30)
			end
		end

		triggerHitstop(targetModel, hitstopDur)
		flashTarget(targetModel, color, math.min(impactDur, 0.22))
		triggerCameraShake(shakeIntensity, 0.22)
	end)
end

return VfxController
