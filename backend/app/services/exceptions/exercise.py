class ExerciseServiceError(Exception):
    pass


class UnknownMuscleGroupsError(ExerciseServiceError):
    def __init__(self, codes: list[str]) -> None:
        self.codes = codes

        message = "Unknown muscle groups: " + ", ".join(codes)
        super().__init__(message)


class ConflictingMuscleGroupsError(ExerciseServiceError):
    def __init__(self, parent_code: str, child_code: str) -> None:
        super().__init__(
            f"Cannot select both muscle group {parent_code} and subgroup {child_code}"
        )


class ExerciseNotFoundError(ExerciseServiceError):
    pass


class SystemExerciseModificationError(ExerciseServiceError):
    pass


class ArchivedExerciseError(ExerciseServiceError):
    pass


class ExerciseCopyNotAllowedError(ExerciseServiceError):
    pass
