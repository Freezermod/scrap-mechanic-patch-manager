	-- Reuse only a successful preview in this simulation tick. The first
	-- frame of a click must run both original checks before acting.
	local tick = sm.game.getCurrentTick()
	local root = self.selectedBodies[1] or targetBody
	local passive = primaryState == sm.tool.interactState.null
		and secondaryState == sm.tool.interactState.null and not self.forced
	local memo = self.liftPreviewMemo
	self.liftPreviewMemo = nil
	if passive and memo and tick == memo.tick and self.selectedBodies == memo.selection
			and root and root == memo.root and sm.exists(root)
			and root:isDynamic() and root:isLiftable() then
		isCarryable = self.selectedBodies[1] ~= nil
		isSelectable = not isCarryable
		self.hoverBodies = memo.hover
		self.liftPreviewMemo = memo
	else
-- STOCK SELECTION
		if passive and (isCarryable or isSelectable) then
			self.liftPreviewMemo = {
				tick = tick, root = root, hover = self.hoverBodies, selection = self.selectedBodies
			}
		end
	end
-- STOCK UNSELECT
	local okPosition, liftLevel
	local current = self.liftPreviewMemo
	local pos = self.liftPos
	if current and isCarryable and current.rotation == self.rotationIndex
			and current.x == pos.x and current.y == pos.y and current.z == pos.z then
		okPosition, liftLevel = current.valid, current.level
	else
		okPosition, liftLevel = sm.tool.checkLiftCollision( self.selectedBodies, self.liftPos, self.rotationIndex )
		if current and isCarryable then
			current.rotation = self.rotationIndex
			current.x, current.y, current.z = pos.x, pos.y, pos.z
			current.valid, current.level = okPosition, liftLevel
		end
	end
