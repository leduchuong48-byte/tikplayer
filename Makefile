.PHONY: check-gpu

check-gpu:
	docker exec -it tikplayer ls -l /dev/dri
	docker exec -it tikplayer ffmpeg -hide_banner -hwaccels
	docker exec -it tikplayer ffmpeg -hide_banner -encoders | grep -E "vaapi|qsv" || true
	docker exec -it tikplayer vainfo || true
