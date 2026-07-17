.PHONY: init doctor demo new html build verify test archive-all archive-plan archive-apply archive-index

init:
	python3 src/timely.py init

doctor:
	python3 src/timely.py doctor

demo:
	python3 src/timely.py demo

new:
	python3 src/timely.py new

html:
	python3 src/generate.py $(if $(CONTENT_FILE),--content "$(CONTENT_FILE)",)

build:
	./scripts/build.sh

verify: build

test:
	python3 -m unittest discover -s tests -v

archive-plan:
	python3 src/archive.py plan

archive-all:
	python3 src/archive.py archive-all

archive-apply:
	python3 src/archive.py apply --yes

archive-index:
	python3 src/archive.py rebuild-index
